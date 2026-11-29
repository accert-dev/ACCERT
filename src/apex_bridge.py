"""Pass ACCERT capital cost results to APEX.

When an ACCERT input has ``post_process { occ = true }``, ACCERT writes
``<ref_model>_post_<timestamp>.csv``. This module reads the total OCC from
that file and puts it in the ``overrides`` block of an APEX scenario, so APEX
prices the plant with the ACCERT capital cost instead of its own estimate.

Example::

    python src/apex_bridge.py --post-csv AP1000_post_20261110_101500.csv \\
        --scenario tutorial/apex/AP1000.apex.json \\
        --output apex_input.json --run

APEX reads an external OCC as USD2025 $/kWe and does not escalate it again,
so the ACCERT value must be escalated to 2025 (the ACCERT default).
Before writing the APEX input the bridge checks the combination and stops on
a dollar-year mismatch; other doubtful cases are printed as warnings.
"""

import argparse
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pandas as pd

SRC_DIR = Path(__file__).resolve().parent
APEX_SRC = SRC_DIR / "APEX" / "src"

APEX_DOLLAR_YEAR = 2025
APEX_SCENARIOS = ("greenfield", "c2n", "uprate")
CAPACITY_TOLERANCE = 0.01


def read_accert_occ(post_csv, metric="total_OCC"):
    """Read ``metric`` from an ACCERT post-process CSV.

    Returns a dict with ``occ`` ($/kWe), ``dollar_year`` and ``electric_mw``
    (the electric power ACCERT divided by; None if it cannot be recovered).
    """
    post = pd.read_csv(post_csv)
    required = ("metric", "value_escalated_dollar_per_kw", "escalated_dollar_year")
    missing = [col for col in required if col not in post.columns]
    if missing:
        raise ValueError(
            f"{post_csv} is not a current ACCERT post-process file "
            f"(missing {', '.join(missing)}). Use the *_post_*.csv written by "
            "ACCERT with post_process { occ = true }."
        )
    row = post.loc[post["metric"].astype(str).eq(metric)]
    if row.empty:
        raise ValueError(f"metric '{metric}' not found in {post_csv}")
    row = row.iloc[0]

    occ = row["value_escalated_dollar_per_kw"]
    if pd.isna(occ):
        raise ValueError(
            f"{post_csv} has no $/kW value for {metric}. "
            "The ACCERT input needs an Electric power entry."
        )
    if occ <= 0:
        raise ValueError(f"{metric} in {post_csv} is {occ}; expected a positive cost")
    if pd.isna(row["escalated_dollar_year"]):
        raise ValueError(f"{post_csv} has no escalated_dollar_year for {metric}")

    electric_mw = None
    if "value_escalated_dollar" in post.columns and pd.notna(row["value_escalated_dollar"]):
        electric_mw = float(row["value_escalated_dollar"]) / float(occ) / 1000.0

    return {
        "occ": float(occ),
        "dollar_year": int(row["escalated_dollar_year"]),
        "electric_mw": electric_mw,
    }


def accert_overrides(post_csv, metric="total_OCC"):
    """Build the APEX ``overrides`` entries for an ACCERT post-process CSV."""
    accert = read_accert_occ(post_csv, metric)
    if accert["dollar_year"] != APEX_DOLLAR_YEAR:
        raise ValueError(
            f"ACCERT OCC in {post_csv} is in {accert['dollar_year']} dollars; "
            f"APEX expects {APEX_DOLLAR_YEAR} dollars. "
            f"Set target_dollar_year = {APEX_DOLLAR_YEAR} in the ACCERT input."
        )
    return {"occ": [True, accert["occ"]], "source_label": "ACCERT"}


def build_apex_input(post_csv, scenario=None, metric="total_OCC"):
    """Return an APEX scenario dict with the ACCERT OCC applied.

    ``scenario`` is an optional APEX JSON file used as the starting point.
    Other entries already in its ``overrides`` block are kept.
    """
    data = {}
    if scenario:
        with open(scenario, "r", encoding="utf-8") as f:
            data = json.load(f)
    overrides = dict(data.get("overrides", {}))
    previous = overrides.get("occ")
    overrides.update(accert_overrides(post_csv, metric))
    if previous and previous[0]:
        print(f"NOTE: OCC override {previous[1]} in {scenario} replaced by the ACCERT value")
    data["overrides"] = overrides
    return data


def import_apex():
    """Import APEX, falling back to the copy under src/APEX."""
    try:
        try:
            import apex
        except ModuleNotFoundError as err:
            if err.name != "apex":
                raise
            sys.path.insert(0, str(APEX_SRC))
            import apex
    except (ModuleNotFoundError, TypeError) as err:
        raise ImportError(
            f"APEX could not be loaded ({err}). Install it from the ACCERT root "
            "with: python -m pip install -e src/APEX  (Python 3.11 or newer)"
        ) from err
    return apex


def _apex_input(data, scenario_type):
    if scenario_type not in APEX_SCENARIOS:
        raise ValueError(f"unknown APEX scenario '{scenario_type}'")
    import_apex()
    from apex.io.config import scenario_from_dict

    return scenario_from_dict(data, scenario=scenario_type)


def _close(a, b):
    return abs(a - b) <= CAPACITY_TOLERANCE * b


def check_scenario(data, scenario_type="greenfield", electric_mw=None):
    """Check an APEX input built by the bridge and return a list of warnings.

    Raises ValueError if the scenario cannot use the ACCERT OCC as given, or
    if APEX does not pick the value up. ``electric_mw`` is the plant size
    ACCERT used (from ``read_accert_occ``).
    """
    inp = _apex_input(data, scenario_type)
    occ = data["overrides"]["occ"][1]
    if inp.dollar_year != "USD2025":
        raise ValueError(
            f"APEX scenario uses {inp.dollar_year}, but the ACCERT OCC is USD2025 "
            "and APEX does not convert it. Set dollar_year to USD2025."
        )

    result = run_apex(data, scenario_type)
    if abs(result.occ_1st_unit_per_kwe - occ) > 1e-6 * occ:
        raise ValueError(
            f"APEX first-unit OCC is {result.occ_1st_unit_per_kwe:,.2f} $/kWe, "
            f"not the ACCERT value {occ:,.2f}; the override was not applied"
        )

    warnings = []
    if scenario_type == "uprate":
        warnings.append(
            "APEX uprate applies the OCC to the added capacity only. The ACCERT "
            "result should be the cost of the uprate, not of the whole plant."
        )
        return warnings

    unit = inp.technical.unit_capacity_mwe
    n_units = inp.technical.n_units
    total = unit * n_units
    if electric_mw is None:
        return warnings
    if n_units > 1 and _close(electric_mw, total):
        if result.effective_avg_occ_per_kwe < occ * (1 - 1e-9):
            warnings.append(
                f"ACCERT costed the whole {electric_mw:,.0f} MWe site, but APEX lowers "
                f"the average OCC from {occ:,.2f} to "
                f"{result.effective_avg_occ_per_kwe:,.2f} $/kWe through multi-unit "
                "savings or learning. If the ACCERT model already includes these, set "
                'apply_multi_unit_saving to false and phasing_strategy to "All at once".'
            )
    elif not _close(electric_mw, unit):
        warnings.append(
            f"ACCERT OCC is based on {electric_mw:,.0f} MWe, but the APEX scenario has "
            f"{n_units} x {unit:,.0f} MWe. $/kWe changes with plant size, so check "
            "that the two describe the same plant."
        )
    return warnings


def run_accert(accert_input, output_dir):
    """Run ACCERT on a SON input and return the new post-process CSV."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    before = {p.resolve() for p in output_dir.glob("*_post_*.csv")}
    subprocess.run(
        [sys.executable, str(SRC_DIR / "Main.py"), "-i", str(Path(accert_input).resolve())],
        cwd=output_dir,
        check=True,
    )
    new = [p for p in output_dir.glob("*_post_*.csv") if p.resolve() not in before]
    if not new:
        raise FileNotFoundError(
            "ACCERT did not write a *_post_*.csv file. "
            "Check that the input has post_process { occ = true }."
        )
    return max(new, key=lambda p: p.stat().st_mtime)


def run_apex(data, scenario_type="greenfield", out_path=None):
    """Evaluate an APEX scenario dict and return the APEX ScenarioResult."""
    inp = _apex_input(data, scenario_type)
    apex = import_apex()
    runner = getattr(apex, f"run_{scenario_type}")
    return runner(inp, out_path=out_path)


def print_result(result):
    print(f"OCC first unit:   {result.occ_1st_unit_per_kwe:,.2f} $/kWe")
    print(f"OCC average:      {result.effective_avg_occ_per_kwe:,.2f} $/kWe")
    print(f"Capacity factor:  {result.capacity_factor:.4f}")
    print(f"Total capacity:   {result.total_cap_mwe:,.1f} MWe")
    print("Prices ($/MWh)")
    for name, value in asdict(result.modes).items():
        print(f"  {name:<20s}{value:10.2f}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Use ACCERT OCC as an APEX input.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("-i", "--accert-input", help="ACCERT SON input; ACCERT is run first")
    source.add_argument("--post-csv", help="existing ACCERT *_post_*.csv file")
    parser.add_argument("--scenario", help="APEX scenario JSON to start from")
    parser.add_argument("--type", choices=APEX_SCENARIOS, default="greenfield",
                        help="APEX scenario type (default greenfield)")
    parser.add_argument("--metric", default="total_OCC", help="ACCERT post-process metric")
    parser.add_argument("-o", "--output", default="apex_input.json", help="APEX JSON to write")
    parser.add_argument("--run", action="store_true", help="also run APEX and print the prices")
    parser.add_argument("--xlsx", help="APEX results workbook (needs --run)")
    args = parser.parse_args(argv)
    if args.xlsx and not args.run:
        parser.error("--xlsx needs --run")

    post_csv = args.post_csv
    if args.accert_input:
        post_csv = run_accert(args.accert_input, Path(args.output).resolve().parent)

    accert = read_accert_occ(post_csv, args.metric)
    data = build_apex_input(post_csv, args.scenario, args.metric)
    print(f"ACCERT {args.metric}: {accert['occ']:,.2f} $/kWe (USD{accert['dollar_year']}) from {post_csv}")
    for message in check_scenario(data, args.type, accert["electric_mw"]):
        print(f"WARNING: {message}")

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"Wrote APEX input {args.output}")

    if args.run:
        result = run_apex(data, args.type, args.xlsx)
        print_result(result)
        if result.xlsx_path:
            print(f"Wrote APEX workbook {result.xlsx_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

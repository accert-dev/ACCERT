"""Pass ACCERT capital cost results to APEX.

When an ACCERT input has ``post_process { occ = true }``, ACCERT writes
``<ref_model>_post_<timestamp>.csv``. This module reads the total OCC from
that file and puts it in the ``overrides`` block of an APEX scenario, so APEX
prices the plant with the ACCERT capital cost instead of its own estimate.

Example::

    python src/apex_bridge.py --post-csv AP1000_post_20261110_101500.csv \\
        --scenario tutorial/apex/AP1000.apex.json \\
        --output apex_input.json --run greenfield

APEX reads an external OCC as USD2025 $/kWe and does not escalate it again,
so the ACCERT value must be escalated to 2025 (the ACCERT default).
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


def read_accert_occ(post_csv, metric="total_OCC"):
    """Return ``(value, dollar_year)`` for ``metric`` in $/kWe.

    ``dollar_year`` is None when the CSV has no ``escalated_dollar_year``
    column.
    """
    post = pd.read_csv(post_csv)
    row = post.loc[post["metric"].astype(str).eq(metric)]
    if row.empty:
        raise ValueError(f"metric '{metric}' not found in {post_csv}")
    if "value_escalated_dollar_per_kw" not in row.columns:
        raise ValueError(
            f"{post_csv} has no value_escalated_dollar_per_kw column. "
            "Rerun ACCERT to get a current post-process file."
        )
    value = row["value_escalated_dollar_per_kw"].iloc[0]
    if pd.isna(value):
        raise ValueError(
            f"{post_csv} has no $/kW value for {metric}. "
            "The ACCERT input needs an Electric power entry."
        )
    year = None
    if "escalated_dollar_year" in row.columns:
        year = int(row["escalated_dollar_year"].iloc[0])
    return float(value), year


def accert_overrides(post_csv, metric="total_OCC"):
    """Build the APEX ``overrides`` entries for an ACCERT post-process CSV."""
    occ, year = read_accert_occ(post_csv, metric)
    if year is not None and year != APEX_DOLLAR_YEAR:
        raise ValueError(
            f"ACCERT OCC in {post_csv} is in {year} dollars; "
            f"APEX expects {APEX_DOLLAR_YEAR} dollars"
        )
    return {"occ": [True, occ], "source_label": "ACCERT"}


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
    overrides.update(accert_overrides(post_csv, metric))
    data["overrides"] = overrides
    return data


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


def import_apex():
    """Import APEX, falling back to the copy under src/APEX."""
    try:
        import apex
    except ModuleNotFoundError as err:
        if err.name != "apex":
            raise
        sys.path.insert(0, str(APEX_SRC))
        import apex
    return apex


def run_apex(data, scenario_type="greenfield", out_path=None):
    """Evaluate an APEX scenario dict and return the APEX ScenarioResult."""
    if scenario_type not in APEX_SCENARIOS:
        raise ValueError(f"unknown APEX scenario '{scenario_type}'")
    apex = import_apex()
    from apex.io.config import scenario_from_dict

    inp = scenario_from_dict(data, scenario=scenario_type)
    runner = getattr(apex, f"run_{scenario_type}")
    return runner(inp, out_path=out_path)


def print_result(result):
    print(f"OCC first unit:   {result.occ_1st_unit_per_kwe:,.2f} $/kWe")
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
    parser.add_argument("--metric", default="total_OCC", help="ACCERT post-process metric")
    parser.add_argument("-o", "--output", default="apex_input.json", help="APEX JSON to write")
    parser.add_argument("--run", choices=APEX_SCENARIOS, help="also run APEX on the result")
    parser.add_argument("--xlsx", help="APEX results workbook (with --run)")
    args = parser.parse_args(argv)

    post_csv = args.post_csv
    if args.accert_input:
        post_csv = run_accert(args.accert_input, Path(args.output).resolve().parent)

    data = build_apex_input(post_csv, args.scenario, args.metric)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"ACCERT {args.metric}: {data['overrides']['occ'][1]:,.2f} $/kWe (USD{APEX_DOLLAR_YEAR})")
    print(f"Wrote APEX input {args.output}")

    if args.run:
        result = run_apex(data, args.run, args.xlsx)
        print_result(result)
        if result.xlsx_path:
            print(f"Wrote APEX workbook {result.xlsx_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

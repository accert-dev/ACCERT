"""CLI for the standalone reliability workbook.

    python -m apex.reliability --json tutorial/apex/reliability_example.json --summary
    python -m apex.reliability --nuclear-role Secondary --peak-demand-mw 1000 \
        --reactor-size-mw 100 --out Reliability_secondary.xlsx
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from apex.reliability import calculator as calc
from apex.reliability.calculator import RECOMMENDATION_BASES
from apex.reliability.inputs import (
    PRIMARY,
    SECONDARY,
    ReliabilityInputs,
    normalize_role,
)
from apex.reliability.report import ReliabilityReportOptions

#: CLI flag -> (python type, help text).
_OPTS: dict[str, tuple[type, str]] = {
    "target_reliability": (float, "desired system reliability (0-1)"),
    "grid_reliability": (float, "grid import reliability (0-1)"),
    "peak_demand_mw": (float, "facility peak demand, MW"),
    "reactor_size_mw": (float, "per-unit nuclear capacity, MW"),
    "refueling_cycle_months": (int, "months between refueling outages"),
    "refueling_duration_months": (int, "months offline per refueling"),
    "nuc_forced_outage_rate": (float, "nuclear forced outage rate (0-1)"),
    "grid_import_capacity_mw": (float, "grid import capacity, MW"),
    "diesel_total_capacity_mw": (float, "diesel capacity, MW"),
    "diesel_fail_to_start": (float, "diesel fail-to-start probability (standby)"),
    "diesel_forced_outage_rate": (float, "diesel unavailability (continuous duty)"),
    "project_duration_years": (int, "project horizon, years"),
    "commissioning_interval_months": (int, "months between unit startups"),
    "first_nuclear_start_year": (int, "project year the first unit starts"),
    "starting_nuclear_batch": (int, "units commissioned in the first batch"),
}

#: Legacy flag spellings accepted by the former top-level `apex reliability`
#: parser (src/apex/cli.py). Preserved here so existing scripts keep working
#: now that the top-level CLI delegates to this module.
_OPTION_ALIASES: dict[str, tuple[str, ...]] = {
    # The old top-level CLI treated --mwe as peak demand when
    # --peak-demand was not supplied.
    "peak_demand_mw": ("--peak-demand", "--mwe"),
    "reactor_size_mw": ("--reactor-size",),
    "refueling_cycle_months": ("--refuel-cycle",),
    "refueling_duration_months": ("--refuel-duration",),
    "nuc_forced_outage_rate": ("--forced-outage",),
    "grid_import_capacity_mw": ("--grid-import",),
    "diesel_total_capacity_mw": ("--diesel-capacity",),
    "diesel_fail_to_start": ("--diesel-fail",),
    "project_duration_years": ("--project-years",),
    "commissioning_interval_months": ("--commissioning-interval",),
    "first_nuclear_start_year": ("--first-start-year",),
    "starting_nuclear_batch": ("--starting-batch",),
}


def _role(value: str) -> str:
    """argparse `type` hook: normalize BEFORE the `choices` check, so
    'Secondary', 'secondary' and the deprecated aliases are all accepted."""
    try:
        return normalize_role(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _non_negative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("value must be non-negative")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="apex-reliability",
        description="Multi-unit supply reliability workbook "
        "(Primary/Secondary nuclear role).",
    )
    p.add_argument(
        "--json",
        "--input",
        dest="json_path",
        help="JSON file of reliability inputs; CLI flags override it "
        "(--input is a legacy alias)",
    )
    p.add_argument(
        "--out",
        dest="out_path",
        default=None,
        help="output .xlsx path (default: version-stamped name)",
    )
    p.add_argument(
        "--nuclear-role",
        dest="nuclear_role",
        type=_role,
        choices=(PRIMARY, SECONDARY),
        metavar="ROLE",
        help="Primary (nuclear carries the full load) or Secondary "
        "(nuclear fills the nominal grid/diesel gap); "
        "case-insensitive, 'Backup'/'Peaking' deprecated",
    )
    p.add_argument(
        "--total-units",
        dest="total_units",
        type=_non_negative_int,
        default=None,
        help="explicit fleet size for the console summary, the "
        "Summary 'Selected Fleet Scenario' block and the "
        "Monthly Profile sheet (default: the role's base fleet)",
    )
    p.add_argument(
        "--max-reserves",
        dest="max_reserves",
        type=_non_negative_int,
        default=5,
        help="reserve units searched when recommending a fleet (default 5)",
    )
    p.add_argument(
        "--recommendation-basis",
        dest="recommendation_basis",
        choices=RECOMMENDATION_BASES,
        default="legacy_mature",
        help="how a scenario converts total units into active units "
        "(default legacy_mature = legacy scenario policy)",
    )
    p.add_argument("--summary", action="store_true", help="print results to stdout")
    p.add_argument(
        "--no-workbook", action="store_true", help="compute only; do not write the .xlsx"
    )
    for name, (value_type, help_text) in _OPTS.items():
        canonical_flag = f"--{name.replace('_', '-')}"
        aliases = _OPTION_ALIASES.get(name, ())
        if aliases:
            help_text = f"{help_text} (legacy aliases: {', '.join(aliases)})"
        p.add_argument(
            canonical_flag, *aliases, dest=name, type=value_type, help=help_text
        )
    return p


def inputs_from_args(args: argparse.Namespace) -> ReliabilityInputs:
    """Load JSON first, then apply explicit CLI overrides."""
    data: dict = {}
    if args.json_path:
        with open(args.json_path, "r", encoding="utf-8") as stream:
            raw = json.load(stream)
        if not isinstance(raw, dict):
            raise ValueError("Reliability JSON root must be an object")
        data.update(raw)
    for name in (*_OPTS, "nuclear_role"):
        value = getattr(args, name, None)
        if value is not None:
            data[name] = value
    return ReliabilityInputs.from_dict(data)


def options_from_args(args: argparse.Namespace) -> ReliabilityReportOptions:
    return ReliabilityReportOptions(
        total_units=args.total_units,
        max_reserves=args.max_reserves,
        recommendation_basis=args.recommendation_basis,
    )


def _print_summary(inp: ReliabilityInputs, opts: ReliabilityReportOptions) -> None:
    basis = opts.recommendation_basis
    units = calc.fleet_size(inp, opts.total_units)
    active, reliability = calc.scenario_assessment(inp, units, basis)
    month, worst = calc.worst_month(inp, units)
    print(f"Nuclear role             : {inp.nuclear_role}")
    print(f"Recommendation basis     : {basis}")
    print(f"Nuclear capacity needed  : {inp.nuclear_capacity_required_mw():,.0f} MW")
    print(
        f"Fleet assessed           : {units} total / {active} active "
        f"(base {inp.base_units_needed()})"
    )
    print(f"Assessed reliability     : {reliability:.8%}")
    print(f"P(system failure)        : {1.0 - reliability:.3e}")
    print(f"Worst month              : #{month} @ {worst:.8%}")
    print(
        f"Meets target             : "
        f"{'YES' if reliability >= inp.target_reliability else 'NO'}"
    )
    rec = calc.recommended_configuration(inp, max_reserves=opts.max_reserves, basis=basis)
    if rec is None:
        print(
            f"Recommended fleet        : target not met within "
            f"{opts.max_reserves} reserve unit(s)"
        )
    else:
        print(
            f"Recommended fleet        : {rec.total_units} total "
            f"(+{rec.reserve_units} reserve, {rec.active_units} active) "
            f"@ {rec.reliability:.8%}"
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        inp = inputs_from_args(args)
        opts = options_from_args(args)
    except (ValueError, OSError) as exc:
        # UnicodeDecodeError and json.JSONDecodeError both subclass ValueError.
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.summary or args.no_workbook:
        _print_summary(inp, opts)

    if not args.no_workbook:
        from apex.reliability import run_reliability

        print("Wrote", run_reliability(inp, out_path=args.out_path, options=opts))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

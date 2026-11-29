"""Command-line interface for APEX pricing and Excel tools."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace

import apex
from apex.io.inputs import ScenarioInput


def _build_inputs(
    args: argparse.Namespace,
    scenario: str,
) -> ScenarioInput:
    """Build inputs from JSON or the selected scenario's canonical defaults."""
    if args.input:
        from apex.io.config import load_scenario

        return load_scenario(
            args.input,
            scenario=scenario,
        )

    if scenario == "greenfield":
        base = ScenarioInput.greenfield_defaults()
    elif scenario == "c2n":
        base = ScenarioInput.c2n_defaults()
    elif scenario == "uprate":
        base = ScenarioInput.uprate_defaults()
    else:
        raise ValueError(
            f"no numeric default constructor is available for {scenario!r}"
        )

    technical = replace(
        base.technical,
        unit_capacity_mwe=(
            args.mwe
            if args.mwe is not None
            else base.technical.unit_capacity_mwe
        ),
        n_units=(
            args.units
            if args.units is not None
            else base.technical.n_units
        ),
    )

    return replace(base, technical=technical)


def main(argv: list[str] | None = None) -> int:
    """Run the APEX command-line interface."""
    effective_argv = list(argv) if argv is not None else sys.argv[1:]

    # Delegate reliability entirely to its dedicated CLI. This preserves its
    # role normalization, JSON handling, recommendation options, workbook
    # generation, and legacy flag aliases in one implementation.
    if effective_argv and effective_argv[0] == "reliability":
        from apex.reliability.cli import main as reliability_main

        return reliability_main(effective_argv[1:])

    parser = argparse.ArgumentParser(
        prog="apex",
        description=(
            "APEX - nuclear PPA/LCOE cost model "
            "(greenfield/c2n/uprate)."
        ),
    )
    parser.add_argument(
        "scenario",
        choices=[
            "greenfield",
            "c2n",
            "uprate",
            "combine",
            "reliability",
            "excel",
            "reliability-excel",
        ],
        help=(
            "scenario or tool to run; 'excel' and the legacy alias "
            "'combine' generate the full combined workbook"
        ),
    )
    parser.add_argument(
        "--out",
        default=None,
        help="output .xlsx path; omit for a headless numeric run",
    )
    parser.add_argument(
        "--input",
        default=None,
        help=(
            "JSON scenario file; omitted fields inherit the selected "
            "scenario's canonical defaults"
        ),
    )
    parser.add_argument(
        "--mwe",
        type=float,
        default=None,
        help=(
            "per-unit capacity in MWe; defaults to the selected scenario's "
            "canonical value"
        ),
    )
    parser.add_argument(
        "--units",
        type=int,
        default=None,
        help=(
            "number of units; defaults to the selected scenario's "
            "canonical value"
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"apex {apex.__version__} ({apex.MANUAL_REV})",
    )

    args = parser.parse_args(effective_argv)

    from apex.version import default_filename

    # Full formula-driven combined workbook.
    if args.scenario in {"excel", "combine"}:
        out = args.out or default_filename("Combined")
        print(f"Wrote {apex.build_combined_excel(out)}")
        return 0

    # Full formula-driven reliability workbook.
    if args.scenario == "reliability-excel":
        out = args.out or default_filename("Reliability")
        print(f"Wrote {apex.build_reliability_excel(out)}")
        return 0

    inp = _build_inputs(args, args.scenario)

    dispatch = {
        "greenfield": apex.run_greenfield,
        "c2n": apex.run_c2n,
        "uprate": apex.run_uprate,
    }

    result = dispatch[args.scenario](
        inp,
        out_path=args.out,
    )

    if args.out:
        print(f"Wrote {args.out}")
    else:
        print(result.modes)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

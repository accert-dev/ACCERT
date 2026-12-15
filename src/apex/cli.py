"""Command-line interface for APEX pricing."""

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

        loaded = load_scenario(
            args.input,
            scenario=scenario,
        )
        # The --bess* flags still apply, on top of the JSON's storage settings.
        return replace(loaded, storage=_storage_from_args(args, loaded.storage))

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

    return replace(base, technical=technical, storage=_storage_from_args(args, base.storage))


def _storage_from_args(args: argparse.Namespace, default):
    """BESS storage inputs from the --bess-* flags, applied on top of `default`.

    `default` is the scenario's storage (from the canonical defaults or from a
    JSON --input file). Only flags the user actually passed are changed; every
    other field keeps its value from `default`. Passing any --bess-* option (or
    --bess) enables storage; with none, `default` is returned unchanged.
    """
    bess_opts = {
        "bess_power_frac_of_peak": getattr(args, "bess_power_frac", None),
        "bess_duration_hr": getattr(args, "bess_duration", None),
        "energy_cost_per_kwh": getattr(args, "bess_energy_cost", None),
        "power_cost_per_kw": getattr(args, "bess_power_cost", None),
        "grid_connection_cost_per_kwe": getattr(args, "bess_grid_conn", None),
        "fom_fraction_of_overnight_capex": getattr(args, "bess_fom_frac", None),
        "battery_life_years": getattr(args, "bess_life", None),
        "bess_itc_rate": getattr(args, "bess_itc", None),
    }
    given = {k: v for k, v in bess_opts.items() if v is not None}
    if not (getattr(args, "bess", False) or given):
        return default
    return replace(default, enabled=True, **given)


_ANALYSIS_TOOLS = {
    "uq": "apex.analysis.uq",
    "sensitivity": "apex.analysis.sensitivity",
    "uprate-uq": "apex.analysis.uprate_uq",
    "uprate-sensitivity": "apex.analysis.uprate_sensitivity",
}


def main(argv: list[str] | None = None) -> int:
    """Run the APEX command-line interface."""
    effective_argv = list(argv) if argv is not None else sys.argv[1:]

    # Delegate reliability entirely to its dedicated CLI. This preserves its
    # role normalization, JSON handling, recommendation options, workbook
    # generation, and legacy flag aliases in one implementation.
    if effective_argv and effective_argv[0] == "reliability":
        from apex.reliability.cli import main as reliability_main

        return reliability_main(effective_argv[1:])

    # The uncertainty and sensitivity tools have their own options; hand the
    # rest of the command line to them.
    if effective_argv and effective_argv[0] in _ANALYSIS_TOOLS:
        import importlib

        tool = importlib.import_module(_ANALYSIS_TOOLS[effective_argv[0]])
        return tool.main(effective_argv[1:])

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
            "reliability",
            *_ANALYSIS_TOOLS,
        ],
        help="scenario or tool to run (each tool has its own --help)",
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
    parser.add_argument("--bess", action="store_true",
                        help="enable the optional BESS storage adder on all modes")
    parser.add_argument("--bess-power-frac", dest="bess_power_frac", type=float,
                        default=None,
                        help="BESS power as a fraction of total installed NPP "
                             "capacity (implies --bess), e.g. 0.20")
    parser.add_argument("--bess-duration", dest="bess_duration", type=float,
                        default=None, help="BESS duration in hours (default 4)")
    parser.add_argument("--bess-energy-cost", dest="bess_energy_cost", type=float,
                        default=None, help="BESS energy capital cost in $/kWh "
                                           "(implies --bess; default 391)")
    parser.add_argument("--bess-power-cost", dest="bess_power_cost", type=float,
                        default=None, help="BESS power capital cost in $/kW "
                                           "(implies --bess; default 363)")
    parser.add_argument("--bess-grid-conn", dest="bess_grid_conn", type=float,
                        default=None, help="BESS grid-connection cost in $/kW "
                                           "(implies --bess; default 100)")
    parser.add_argument("--bess-fom-frac", dest="bess_fom_frac", type=float,
                        default=None, help="BESS fixed O&M as a fraction of "
                                           "overnight capex/yr (implies --bess; "
                                           "default 0.025)")
    parser.add_argument("--bess-life", dest="bess_life", type=int,
                        default=None, help="BESS life / replacement interval in "
                                           "years (implies --bess; default 15)")
    parser.add_argument("--bess-itc", dest="bess_itc", type=float,
                        default=None, help="BESS ITC rate as a fraction "
                                           "(implies --bess; default 0.30)")

    args = parser.parse_args(effective_argv)

    # Expand a leading ~ in paths (the shell does not do it inside an argument
    # value such as --out=~/x.xlsx) and create the output folder if needed.
    import os
    if args.input:
        args.input = os.path.expanduser(args.input)
    if args.out:
        args.out = os.path.expanduser(args.out)
        parent = os.path.dirname(args.out)
        if parent:
            os.makedirs(parent, exist_ok=True)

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

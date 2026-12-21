"""APEX Sensitivity Analysis (one-at-a-time parameter sweeps + tornado charts).

WHAT IT DOES
    Treats the deterministic APEX engine as a black box and sweeps one parameter
    at a time (holding everything else at the scenario baseline), recording each
    of the four PPA/LCOE prices. Produces a tornado chart per mode showing which
    parameters move the price most, for the Greenfield and C2N scenarios.

    Swept parameters and ranges (per the step-by-step sensitivity spec):
        * Fuel cost ................. 5 - 15   $/MWh        (all modes)
        * Capacity factor (final) ... 85 - 95 %            (all modes)
        * Contract (PPA) duration ... 15 & 30  years       (all modes)
        * Grid electricity price .... 5 - 50   $/MWh       (Mode 3 only)
        * Storage capital cost ...... 0.5x - 1.5x          (all modes; only when
              storage is on) BESS overnight CapEx (power + energy $/unit) scaled.

    NOTE: NPP nameplate capacity is NOT swept here. It is a baseline design
    choice (set on the input sheet as a % over DC peak), not an uncertainty, so
    sweeping it in a tornado is not meaningful. Change it on the input sheet and
    re-run instead.

HOW TO RUN
    apex sensitivity --scenarios greenfield --out sens.xlsx
    apex sensitivity --input my_scenario.json --scenarios greenfield --json-out sens.json
    python -m apex.analysis.sensitivity ...   (same options)
    From Python: apex.analysis.run_sensitivity(inp, "greenfield")

    Options (run with --help for the full list):
        --input <file.json> scenario to start from (default: scenario defaults)
        --points 9          sweep points per parameter (default 9)
        --<kind>-lo/-hi     change a sweep range (fuel, cf, ppa, grid, storage)
        --out <path.xlsx>   results workbook (default APEX_Sensitivity_results.xlsx)
        --json-out <file>   also write a JSON summary of the results

WHERE THE RESULTS ARE
    One Excel workbook: one sheet per scenario with four tornado charts (one per
    mode) plus a "<Scenario> Data" sheet with the sweep tables behind them, and
    the optional JSON summary.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import replace

import numpy as np
import xlsxwriter

from apex.analysis import common as ac


# ======================================================================= #
#  CONFIG
# ======================================================================= #
POINTS_DEFAULT = 9
# Which scenarios run is controlled by --scenarios (default: all of
# BASELINE_CONFIG); the numeric engine exists only for greenfield & c2n.
SCENARIO_TITLE = {"greenfield": "Greenfield", "c2n": "C2N", "uprate": "Uprate"}

# Optional cost-vintage multiplier override (deterministic-sheet B59). None = auto
# (resolved from the dollar-year selection). When set, the sensitivity baseline and
# every swept point rescale to this multiplier so an override on the deterministic
# sheet propagates into the sensitivity results.
VINTAGE_MULT_OVERRIDE = None

# Vintage scale applied to BESS overnight CapEx so the storage adder lands on the
# overridden vintage (the engine applies its OWN dollar multiplier on top). Set per
# run in run_scenario; composed with the storage sweep multiplier in apply_param.
_VINTAGE_STORAGE_SCALE = 1.0

# Each parameter: display label, (low, high), set of modes it applies to, and an
# "apply" function that returns a modified ScenarioInput for a given value.
# modes=None means "all four modes".
# Default low/high ranges. These are overridable per run (CLI flags / the
# interactive workbook) via RANGE_OVERRIDES keyed by the parameter "kind".
# BESS (storage) follows the scenario: OFF by default, like the engine and the
# workbook (BESS_ENABLED = "No"). --storage turns it on (the dashboard passes it
# when the deterministic sheet has BESS_ENABLED = "Yes"); with storage off the
# storage tornado bar is omitted. Power is sized as a fraction of total installed
# NPP capacity (same 0.20 the uprate model uses); every other storage field keeps
# the StorageInputs dataclass default.
STORAGE_ENABLED_DEFAULT = False
BESS_POWER_FRAC = 0.20

PARAMS = [
    ("Fuel cost ($/MWh)", (5.0, 15.0), None, "fuel"),
    ("Capacity factor (%)", (85.0, 95.0), None, "cf"),
    # Contract (PPA) duration: swept at the two contract lengths 15 and 30 years
    # only, so this parameter sweeps exactly {15, 30} (the range below is the
    # default low/high; the sweep snaps to 15-yr steps).
    ("Contract duration (yr)", (15.0, 30.0), None, "ppa"),
    ("Grid price ($/MWh)", (5.0, 50.0), {"mode3"}, "grid"),
    # NOTE: WACC is deliberately NOT swept in the sensitivity analysis. WACC is
    # an UNCERTAIN input in the UQ (sampled there); in the sensitivity analysis
    # it is held FIXED at the deterministic real WACC propagated from the PPA
    # sheet (Greenfield/C2N - PPA B28), via the propagated financial inputs.
    # Storage capital cost swept as a MULTIPLIER on BESS overnight CapEx:
    # the 0.5 / 1.5 ends are the -50% / +50% storage-OCC sweep.
    # Only included when storage is enabled (handled in run_scenario).
    ("Storage capital cost (x)", (0.5, 1.5), None, "storage"),
]

# Filled from CLI flags in main(): {kind: (low, high)} to override the defaults.
RANGE_OVERRIDES = {}
# --storage (STORAGE_ENABLED) adds the default battery when the scenario has
# none; --no-storage (STORAGE_FORCE_OFF) removes it. Otherwise storage follows
# the scenario, e.g. a JSON "storage" section. The storage bar is swept only
# when the baseline has storage on.
STORAGE_ENABLED = STORAGE_ENABLED_DEFAULT
STORAGE_FORCE_OFF = False


def _storage_inputs(mult: float = 1.0):
    """Enabled StorageInputs with overnight BESS CapEx scaled by `mult`.

    Delegates to the shared builder so the sensitivity baseline's BESS adder is
    identical to the UQ deterministic row and the deterministic sheet."""
    return ac.storage_inputs_enabled(mult, power_frac=BESS_POWER_FRAC)


def _effective_params(storage_on: bool | None = None):
    """PARAMS with any RANGE_OVERRIDES applied; storage dropped when disabled."""
    if storage_on is None:
        storage_on = STORAGE_ENABLED
    out = []
    for label, (lo, hi), modes, kind in PARAMS:
        if kind == "storage" and not storage_on:
            continue
        if kind in RANGE_OVERRIDES:
            lo, hi = RANGE_OVERRIDES[kind]
        out.append((label, (float(lo), float(hi)), modes, kind))
    return out


def apply_param(kind: str, base, value: float):
    """Return a ScenarioInput equal to `base` but with one parameter changed."""
    tech = base.technical
    if kind == "fuel":
        return replace(base, overrides=replace(base.overrides, fuel=(True, value)))
    if kind == "cf":
        return replace(base, technical=ac.tech_for_target_cf(tech, value / 100.0))
    if kind == "ppa":
        return replace(base, technical=replace(tech, ppa_duration_yr=int(round(value))))
    if kind == "grid":
        return replace(base, grid_price_per_mwh=value)
    if kind == "storage":
        # Scale the baseline battery's capital costs by the sweep multiplier. The
        # baseline battery already carries the vintage scale (B59), so the swept
        # bar honors it too, and a battery from a JSON scenario keeps its own costs.
        st = base.storage
        return replace(base, storage=replace(
            st,
            energy_cost_per_kwh=st.energy_cost_per_kwh * value,
            power_cost_per_kw=st.power_cost_per_kw * value,
            grid_connection_cost_per_kwe=st.grid_connection_cost_per_kwe * value,
        ))
    raise ValueError(kind)


# ======================================================================= #
#  Sweeps
# ======================================================================= #
def run_scenario(scenario: str, points: int, overrides: dict | None = None,
                 base_input=None) -> dict:
    """Sweep each parameter for one scenario. `base_input` is an optional
    starting ScenarioInput (e.g. from a JSON file); the scenario defaults are
    used otherwise."""
    base = ac.baseline(scenario, overrides, base=base_input)
    # Cost-vintage multiplier: an override on the deterministic sheet (B59) must
    # rebase the sensitivity baseline AND every swept point, so the whole tornado
    # reflects the override (not the default vintage).
    vm = ac.resolve_vintage_mult(base.dollar_year, VINTAGE_MULT_OVERRIDE)
    # Learning-preserving 1st-unit OCC override (direct B67 edit): rebases the
    # sensitivity baseline AND every swept point (so the whole tornado reflects the
    # overridden 1st-unit OCC with learning/phasing kept on, matching the sheet).
    occ_1st_ovr = (overrides or {}).get("occ_1st")
    if occ_1st_ovr is not None:
        occ_1st_ovr = float(occ_1st_ovr)
    # AS-TYPED overrides of normally-formula cells (B85 Total O&M, B28 real WACC):
    # they rebase the sensitivity baseline AND every swept point, so the whole tornado
    # reflects the overridden value (the user's rule: a typed literal is THE value for
    # that cell, its equation ignored). Neither total O&M nor WACC is itself a swept
    # parameter here (sensitivity sweeps fuel/CF/PPA/grid/storage and holds WACC fixed
    # at the deterministic value), so these overrides never collide with a sweep.
    total_om_ovr = (overrides or {}).get("total_om_value")
    if total_om_ovr is not None:
        total_om_ovr = float(total_om_ovr)
    wacc_real_ovr = (overrides or {}).get("wacc_real_value")
    if wacc_real_ovr is not None:
        wacc_real_ovr = float(wacc_real_ovr)
    # AS-TYPED learning-rate override (direct edit of the Learning Rate cell):
    # rebases the baseline AND every sweep point (learning rate is not a swept
    # parameter), so the whole tornado sits on the overridden learning rate.
    learning_rate_ovr = (overrides or {}).get("learning_rate_value")
    if learning_rate_ovr is not None:
        learning_rate_ovr = float(learning_rate_ovr)
    # BESS overnight CapEx must honor the vintage override the same way the
    # deterministic sheet's B59 scales its BESS adder (the engine applies its own
    # dollar multiplier on top, so we pre-scale by vintage_mult / engine_mult).
    global _VINTAGE_STORAGE_SCALE
    _VINTAGE_STORAGE_SCALE = ac.vintage_scale(base, vm)
    # Storage follows the scenario; --storage adds the default battery (vintage-
    # scaled) when the scenario has none, and --no-storage removes it.
    if STORAGE_FORCE_OFF:
        base = replace(base, storage=replace(base.storage, enabled=False))
    elif STORAGE_ENABLED and not base.storage.enabled:
        base = replace(base, storage=_storage_inputs(_VINTAGE_STORAGE_SCALE))
    base_prices = ac.evaluate_deterministic(scenario, base, vintage_mult=vm,
                                            occ_1st=occ_1st_ovr,
                                            total_om_value=total_om_ovr,
                                            wacc_real_value=wacc_real_ovr,
                                            learning_rate_value=learning_rate_ovr)

    sweeps = []        # per-parameter: label, xs, {mode: [prices]}, modes_set
    tornado = {m: [] for m in ac.MODES}   # per mode: list of (label, low_price, high_price)

    for label, (lo, hi), modes, kind in _effective_params(base.storage.enabled):
        applies = set(ac.MODES) if modes is None else modes
        if kind == "ppa":
            # The contract duration is swept at 15-year steps (15 & 30 by
            # default). Snap [lo, hi] to 15-yr steps.
            step = 15
            vals = [v for v in range(int(np.ceil(lo / step) * step),
                                     int(hi) + 1, step)]
            xs = np.array(vals, dtype=float) if vals else np.array([float(hi)])
        else:
            xs = np.linspace(lo, hi, points)
        curves = {m: [] for m in ac.MODES}
        for v in xs:
            prices = ac.evaluate_deterministic(scenario, apply_param(kind, base, float(v)),
                                               vintage_mult=vm, occ_1st=occ_1st_ovr,
                                               total_om_value=total_om_ovr,
                                               wacc_real_value=wacc_real_ovr,
                                               learning_rate_value=learning_rate_ovr)
            for m in ac.MODES:
                curves[m].append(prices[m])
        sweeps.append({"label": label, "xs": xs, "curves": curves, "modes": applies})
        # tornado endpoints (low/high) for each mode this parameter applies to
        for m in applies:
            tornado[m].append((label, curves[m][0], curves[m][-1]))

    return {"scenario": scenario, "base": base, "base_prices": base_prices,
            "sweeps": sweeps, "tornado": tornado, "points": points}


# ======================================================================= #
#  Excel output
# ======================================================================= #
def _fmts(wb):
    return {
        "title": wb.add_format({"bold": True, "font_size": 15}),
        "h1": wb.add_format({"bold": True, "font_size": 12, "font_color": "#1F3864"}),
        "hdr": wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "border": 1, "align": "center"}),
        "cell": wb.add_format({"border": 1}),
        "num": wb.add_format({"border": 1, "num_format": "0.00"}),
        "lbl": wb.add_format({"bold": True}),
        "wrap": wb.add_format({"text_wrap": True, "valign": "top"}),
    }


def _write_overview(wb, f, points, uprate_note=True):
    ws = wb.add_worksheet("Overview")
    ws.set_column("A:A", 30)
    ws.set_column("B:C", 20)
    ws.write("A1", "APEX - Sensitivity Analysis (one-at-a-time)", f["title"])
    ws.write(2, 0, "Generated", f["lbl"]); ws.write(2, 1, time.strftime("%Y-%m-%d %H:%M:%S"))
    ws.write(3, 0, "Sweep points per parameter", f["lbl"]); ws.write(3, 1, points)
    ws.write(4, 0, "Prices reported", f["lbl"]); ws.write(4, 1, "Phased DCF prices ($/MWh)")
    r = 6
    ws.write(r, 0, "Swept parameters", f["h1"]); r += 1
    ws.write_row(r, 0, ["Parameter", "Low", "High", "Applies to"], f["hdr"]); r += 1
    for label, (lo, hi), modes, _ in _effective_params():
        ws.write(r, 0, label, f["cell"]); ws.write(r, 1, lo, f["cell"])
        ws.write(r, 2, hi, f["cell"])
        ws.write(r, 3, "all modes" if modes is None else ", ".join(sorted(modes)), f["cell"])
        r += 1
    r += 2
    if uprate_note:
        ws.write(r, 0, "Uprate", f["h1"]); r += 1
        ws.set_row(r, 140)
        ws.merge_range(r, 0, r, 3, ac.UPRATE_NOTE, f["wrap"])


def _write_scenario_sheet(wb, f, res):
    scn = res["scenario"]
    title = SCENARIO_TITLE[scn]
    sheet = f"{title}"
    ws = wb.add_worksheet(sheet)
    data_name = f"{title} Data"
    data_ws = wb.add_worksheet(data_name)
    ws.set_column("A:A", 24)
    ws.set_column("B:F", 13)
    data_ws.set_column("A:Z", 13)

    ws.write("A1", f"{title} - sensitivity (tornado charts, phased $/MWh)", f["title"])
    # Baseline prices
    ws.write(2, 0, "Baseline price", f["h1"])
    ws.write_row(3, 0, ["", "Mode 1", "Mode 2", "Mode 3", "Mode 4"], f["hdr"])
    ws.write(4, 0, "$/MWh", f["cell"])
    for i, m in enumerate(ac.MODES):
        ws.write(4, 1 + i, res["base_prices"][m], f["num"])

    # ---- Tornado chart source on the Data sheet, then charts on main sheet ----
    # For each mode build a table: label | base_left | low_bar | high_bar
    # where bars are drawn as a stacked bar from min(effect) with an invisible
    # base, classic tornado construction.
    drow = 0
    chart_anchor = 6
    for mi, m in enumerate(ac.MODES):
        base_price = res["base_prices"][m]
        items = res["tornado"][m]   # list of (label, low_price, high_price)
        # sort by total swing descending so the biggest driver is on top
        items = sorted(items, key=lambda t: abs(t[2] - t[1]), reverse=True)

        data_ws.write(drow, 0, f"{ac.MODE_LABELS[m]} tornado", f["lbl"]); drow += 1
        hdr0 = drow
        data_ws.write_row(drow, 0, ["Parameter", "base_offset", "below", "above",
                                    "low $", "high $"], f["hdr"]); drow += 1
        first = drow
        for (label, lo_p, hi_p) in items:
            seg_lo, seg_hi = min(lo_p, hi_p), max(lo_p, hi_p)
            base_offset = seg_lo                       # invisible part up to range start
            below = max(base_price - seg_lo, 0.0)      # from low end up to baseline
            above = max(seg_hi - base_price, 0.0)      # from baseline to high end
            # If baseline lies outside [seg_lo, seg_hi] draw whole range on one side.
            if base_price < seg_lo:
                below, above = 0.0, seg_hi - seg_lo
                base_offset = seg_lo
            elif base_price > seg_hi:
                below, above = seg_hi - seg_lo, 0.0
                base_offset = seg_lo
            data_ws.write(drow, 0, label)
            data_ws.write(drow, 1, round(base_offset, 2))
            data_ws.write(drow, 2, round(below, 2))
            data_ws.write(drow, 3, round(above, 2))
            data_ws.write(drow, 4, round(lo_p, 2))
            data_ws.write(drow, 5, round(hi_p, 2))
            drow += 1
        last = drow - 1
        drow += 1   # spacer

        chart = wb.add_chart({"type": "bar", "subtype": "stacked"})
        chart.add_series({"name": "base", "categories": [data_name, first, 0, last, 0],
                          "values": [data_name, first, 1, last, 1], "fill": {"none": True}})
        chart.add_series({"name": "below baseline", "categories": [data_name, first, 0, last, 0],
                          "values": [data_name, first, 2, last, 2], "fill": {"color": "#8FAADC"}})
        chart.add_series({"name": "above baseline", "categories": [data_name, first, 0, last, 0],
                          "values": [data_name, first, 3, last, 3], "fill": {"color": "#C55A11"}})
        chart.set_title({"name": f"{title}: {ac.MODE_LABELS[m]} (baseline {base_price:.2f})"})
        chart.set_x_axis({"name": "$/MWh", "min": _axis_min(items), "num_format": "0.00"})
        # series 0 is the invisible offset that floats each bar -> hide from legend
        chart.set_legend({"position": "bottom", "delete_series": [0]})
        chart.set_size({"width": 520, "height": 300})
        row_anchor = chart_anchor + (mi // 2) * 16
        col_anchor = (mi % 2) * 9
        ws.insert_chart(row_anchor, col_anchor, chart)


def _axis_min(items):
    lows = [min(lo, hi) for (_, lo, hi) in items]
    m = min(lows) if lows else 0.0
    return max(0.0, m - 0.05 * abs(m))


def _write_uprate_sheet(wb, f):
    ws = wb.add_worksheet("Uprate")
    ws.set_column("A:A", 100)
    ws.write("A1", "Uprate - sensitivity", f["title"])
    ws.set_row(2, 160)
    ws.write(2, 0, ac.UPRATE_NOTE, f["wrap"])


def write_workbook(results, out_path, points, uprate_note=True):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb = xlsxwriter.Workbook(out_path)
    f = _fmts(wb)
    _write_overview(wb, f, points, uprate_note=uprate_note)
    for res in results:
        _write_scenario_sheet(wb, f, res)
    if uprate_note:
        _write_uprate_sheet(wb, f)
    wb.close()
    return out_path


# ======================================================================= #
def summary(results) -> dict:
    """JSON-ready summary of run_scenario results: the baseline prices and,
    per mode, each parameter's (low, high) price for the tornado."""
    return {
        res["scenario"]: {
            "baseline": {m: float(v) for m, v in res["base_prices"].items()},
            "tornado": {m: [{"parameter": label, "low": float(lo), "high": float(hi)}
                            for label, lo, hi in bars]
                        for m, bars in res["tornado"].items()},
            "points": res["points"],
        }
        for res in results
    }


def main(argv=None):
    p = argparse.ArgumentParser(prog="apex sensitivity",
                                description="APEX sensitivity analysis (tornado charts).")
    p.add_argument("--input", default=None,
                   help="scenario JSON to start from; fields it leaves out take the "
                        "scenario defaults, and the flags below apply on top")
    p.add_argument("--json-out", dest="json_out", default=None,
                   help="also write a JSON summary of the results to this file")
    p.add_argument("--points", type=int, default=POINTS_DEFAULT,
                   help="sweep points per parameter (default 9)")
    p.add_argument("--out", default="APEX_Sensitivity_results.xlsx",
                   help="output .xlsx (default: APEX_Sensitivity_results.xlsx in the current folder)")
    # Per-parameter sweep range overrides (low/high); also set in the workbook.
    for kind, lo_help, hi_help in (
        ("fuel", "fuel low $/MWh", "fuel high $/MWh"),
        ("cf", "capacity-factor low %%", "capacity-factor high %%"),
        ("ppa", "contract-duration low yr", "contract-duration high yr"),
        ("grid", "grid-price low $/MWh", "grid-price high $/MWh"),
        ("storage", "storage-cost multiplier low (e.g. 0.5)",
         "storage-cost multiplier high (e.g. 1.5)"),
    ):
        p.add_argument("--%s-lo" % kind, dest="%s_lo" % kind, type=float, default=None, help=lo_help)
        p.add_argument("--%s-hi" % kind, dest="%s_hi" % kind, type=float, default=None, help=hi_help)
    p.add_argument("--storage", dest="storage", action="store_true",
                   help="include the BESS storage adder (off by default, like the engine and the workbook; the dashboard passes this when BESS_ENABLED = Yes)")
    p.add_argument("--no-storage", dest="no_storage", action="store_true",
                   help="disable the BESS storage adder (omits the storage tornado bar)")
    p.add_argument("--no-uprate-note", dest="no_uprate_note", action="store_true",
                   help="omit the 'Uprate' placeholder note sheet (uprate now has "
                        "its own dedicated workbook)")
    ac.add_baseline_args(p)
    args = p.parse_args(argv)

    # Storage follows the scenario unless --storage / --no-storage is given.
    global STORAGE_ENABLED, STORAGE_FORCE_OFF, VINTAGE_MULT_OVERRIDE
    STORAGE_ENABLED = args.storage and not args.no_storage
    STORAGE_FORCE_OFF = args.no_storage
    if getattr(args, "vintage_mult", None) is not None:
        VINTAGE_MULT_OVERRIDE = args.vintage_mult

    # Collect any range overrides: both lo and hi must be given for a parameter.
    for kind in ("fuel", "cf", "ppa", "grid", "storage"):
        lo = getattr(args, "%s_lo" % kind)
        hi = getattr(args, "%s_hi" % kind)
        if lo is not None and hi is not None:
            RANGE_OVERRIDES[kind] = (lo, hi)
        elif (lo is None) != (hi is None):
            print(f"  note: ignoring --{kind}-lo/--{kind}-hi (need BOTH to override).")

    print(f"APEX Sensitivity Analysis  (points={args.points})")
    overrides = ac.overrides_from_args(args)
    results = []
    for scn in args.scenarios:
        t = time.time()
        print(f"  running {SCENARIO_TITLE[scn]} ...", end="", flush=True)
        base_input = ac.load_base(args.input, scn) if args.input else None
        results.append(run_scenario(scn, args.points, overrides, base_input=base_input))
        print(f" done ({time.time() - t:.1f}s)")
    print("  Uprate: not part of this tool; run `apex uprate-sensitivity`.")

    out = write_workbook(results, os.path.expanduser(args.out), args.points,
                         uprate_note=False)
    print(f"\nWrote {os.path.abspath(out)}")
    if args.json_out:
        json_path = os.path.abspath(os.path.expanduser(args.json_out))
        os.makedirs(os.path.dirname(json_path), exist_ok=True)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(summary(results), f, indent=2)
        print(f"Wrote {json_path}")
    print("Open it and see each scenario sheet for the four tornado charts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

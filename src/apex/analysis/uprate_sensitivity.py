"""APEX UPRATE Sensitivity Analysis (one-at-a-time sweeps + tornado charts).

Companion to ``apex.analysis.sensitivity`` (greenfield / C2N), but for the **Uprate**
scenario. This driver sweeps the standalone model in ``apex.analysis.uprate_model`` (which
gives the same prices as the Uprate workbook and numeric engine) one parameter
at a time (holding everything else at the uprate baseline) and records each of
the four PPA/LCOE prices, producing a tornado chart per mode.

SWEPT PARAMETERS (uprate)
    * Fuel cost ................. 5 - 15   $/MWh        (all modes)
    * Capacity factor .......... 85 - 95 %             (all modes)
    * Contract (PPA) duration .. 15 & 30  years        (all modes)
    * Grid electricity price ... 5 - 50   $/MWh        (Mode 3 only)
    * Storage capital cost ..... -50% / +50%           (all modes)
          BESS overnight CapEx scaled 0.5x / 1.5x (bess_cost_mult).

DETERMINISTIC BASELINE
    Every editable 'Uprate - PPA' input propagates in and defines the baseline the
    tornado is measured against, so when the deterministic inputs change and the
    sheet is refreshed the sensitivity baseline (and every bar) tracks the NEW
    deterministic LCOE/PPA result. Unset -> uprate_model module default. See the
    --unit-cap-mwe / --tax-rate / --project-life-yr / ... flags.

    NOTE: Uprate capacity and DC peak are FIXED at 100 MWe for the scoped
    representative scenario (1 PWR unit, 1100 MWe after an EPU). Neither is swept
    and neither is a flag. PWR only; there are no BWR values.
    NOTE: WACC is NOT swept here. For sensitivity, WACC is held FIXED at the
    deterministic real WACC propagated from the 'Uprate - PPA' sheet (cell B55).
    (WACC is sampled only in the UQ / Monte-Carlo analysis.)

HOW TO RUN
    apex uprate-sensitivity --out uprate_sens.xlsx
    python -m apex.analysis.uprate_sensitivity ...   (same options)
    Options:
        --points 9           sweep points per parameter (default 9)
        --reactor PWR        PWR only (BWR is not modelled)
        --occ-source Default|INL2025
        --<kind>-lo / --<kind>-hi   override any sweep range
        --out <path.xlsx>
"""

from __future__ import annotations

import argparse
import os
import time
from dataclasses import replace

import numpy as np
import xlsxwriter

from apex.analysis import common as ac
from apex.analysis import uprate_model as au


# ======================================================================= #
#  CONFIG
# ======================================================================= #
POINTS_DEFAULT = 9
REACTOR_TYPE = "PWR"                 # PWR only (uprate is scoped to PWR; no BWR)
OCC_SOURCE = "Default"

# Scoped representative uprate scenario (data limitation): a single PWR unit,
# 1100 MWe after a 100-MWe uprate (EPU), with the data-center peak load matched
# to the uprate. Both are FIXED at 100 MWe. Explained in plain text on the sheet.
UPRATE_CAPACITY = 100.0             # MWe of added (uprate) capacity, fixed
UPRATE_DC_PEAK = 100.0             # MWe data-center peak load, fixed
DC_PEAK = UPRATE_DC_PEAK
UPRATE_SCENARIO_TEXT = (
    "Scoped representative scenario (data limitation for uprate): 1 unit, PWR "
    "uprate, 1100 MWe after the uprate (an Extended Power Uprate, EPU adding "
    "100 MWe). The uprate capacity and the data-center peak load are both held "
    "fixed at 100 MWe. Only PWR is considered; there are no BWR values. "
    "WACC is NOT swept here: it is held fixed at the deterministic real WACC "
    "propagated from the 'Uprate - PPA' sheet (cell B55)."
)


def _resolved_capacity_mwe() -> float:
    """Uprate capacity is fixed at 100 MWe for the scoped scenario."""
    return UPRATE_CAPACITY

# Each parameter: label, (low, high), modes-set (None=all), kind.
# Storage capital cost is swept as a MULTIPLIER on BESS overnight CapEx: the
# low/high ends 0.5 / 1.5 are the -50% / +50% storage-OCC sweep.
PARAMS = [
    ("Fuel cost ($/MWh)", (5.0, 15.0), None, "fuel"),
    ("Capacity factor (%)", (85.0, 95.0), None, "cf"),
    # PPA term swept at 15 & 30 years only.
    ("Contract duration (yr)", (15.0, 30.0), None, "ppa"),
    ("Grid price ($/MWh)", (5.0, 50.0), {"mode3"}, "grid"),
    ("Storage capital cost (x)", (0.5, 1.5), None, "storage"),
]

RANGE_OVERRIDES = {}
# Storage on/off for this run: OFF by default, like the engine and the workbook
# (BESS_ENABLED = "No"). --storage turns it on (the dashboard passes it when
# BESS_ENABLED = "Yes"); off also drops the storage tornado bar.
STORAGE_ENABLED = False
# Energy policy (tax credit): "ITC" (default 30%) or "PTC" ($30/MWh).
CREDIT_TYPE = "ITC"

# Deterministic-sheet propagation: every editable 'Uprate - PPA' input flows in
# here and defines the baseline the tornado is measured against, so when the user
# changes a deterministic input and refreshes, the sensitivity baseline (and
# therefore every bar) tracks the NEW deterministic result. None -> module
# default. Parameters that are themselves SWEPT here (fuel, cf, ppa duration,
# grid price, storage mult) still get their baseline value from PROP but are
# overridden across the sweep range.
PROP: dict[str, float | int | str | None] = {
    "unit_cap_mwe": None, "total_units": None, "refuel_cycle_mo": None,
    "refuel_outage_mo": None, "unplanned_outage": None, "project_life_yr": None, "cf_override": None,
    "ppa_duration_yr": None, "cop": None, "fom_mode": None, "fuel_mult": None,
    "debt_share": None, "rd_nominal": None, "re_nominal": None,
    "eq_constr_premium": None, "tax_rate": None, "inflation": None,
    "residual_value_pct": None, "itc_rate": None, "ptc_rate": None,
    "gcc_base": None, "construction_years": None, "wacc_real": None,
    "grid_price": None, "dc_cost_of_capital_real": None, "dc_ownership_share": None,
    # Direct cost-cell overrides typed on the Uprate sheet (B91/B129/B132). Not
    # tornado parameters themselves (fuel is swept, but its baseline moves with the
    # override too); they rebase the baseline so every bar tracks the new sheet value.
    "occ_per_kwe": None,         # B91  OCC $/kWe typed over the formula
    "fom_per_mwh": None,         # B129 site O&M $/MWh typed over the formula
    "fuel_per_mwh": None,        # B132 fuel $/MWh typed over the formula (baseline)
    "vom_per_mwh": None,         # B130 variable O&M $/MWh (direct edit or EXT_VOM)
}
_PROP_FLOAT_KEYS = (
    "unit_cap_mwe", "refuel_cycle_mo", "refuel_outage_mo", "unplanned_outage", "cf_override",
    "cop", "fuel_mult", "debt_share", "rd_nominal", "re_nominal",
    "eq_constr_premium", "tax_rate", "inflation", "residual_value_pct",
    "itc_rate", "ptc_rate", "gcc_base", "wacc_real", "grid_price",
    "dc_cost_of_capital_real", "dc_ownership_share",
    "occ_per_kwe", "fom_per_mwh", "fuel_per_mwh", "vom_per_mwh",
)
_PROP_INT_KEYS = ("total_units", "project_life_yr", "ppa_duration_yr")


def _prop_kwargs() -> dict:
    """Propagated deterministic inputs -> UprateInputs kwargs (None omitted)."""
    kw: dict = {}
    for k in _PROP_FLOAT_KEYS:
        v = PROP.get(k)
        if v is not None:
            kw[k] = float(v)
    for k in _PROP_INT_KEYS:
        v = PROP.get(k)
        if v is not None:
            kw[k] = int(round(float(v)))
    if PROP.get("fom_mode") is not None:
        kw["fom_mode"] = str(PROP["fom_mode"])
    if PROP.get("construction_years") is not None:
        kw["construction_years"] = int(round(float(PROP["construction_years"])))
    return kw


def _effective_params():
    out = []
    for label, (lo, hi), modes, kind in PARAMS:
        if kind == "storage" and not STORAGE_ENABLED:
            continue
        if kind in RANGE_OVERRIDES:
            lo, hi = RANGE_OVERRIDES[kind]
        out.append((label, (float(lo), float(hi)), modes, kind))
    return out


def _base_inputs() -> au.UprateInputs:
    kw = dict(reactor_type=REACTOR_TYPE, occ_source=OCC_SOURCE,
              dc_peak_mwe=DC_PEAK, uprate_capacity_mwe=_resolved_capacity_mwe(),
              bess_enabled=STORAGE_ENABLED, credit_type=CREDIT_TYPE)
    kw.update(_prop_kwargs())
    return au.UprateInputs(**kw)


def apply_param(kind: str, base: au.UprateInputs, value: float) -> au.UprateInputs:
    """Return an UprateInputs equal to `base` but with one parameter changed.

    Capacity factor is set by deriving the refuel/outage split is not exposed, so
    CF is applied via a direct override field on the model (cf override).
    """
    if kind == "fuel":
        return replace(base, fuel_per_mwh=value)
    if kind == "cf":
        return replace(base, cf_override=value / 100.0)
    if kind == "ppa":
        return replace(base, ppa_duration_yr=int(round(value)))
    if kind == "grid":
        return replace(base, grid_price=value)
    if kind == "storage":
        return replace(base, bess_cost_mult=value)
    raise ValueError(kind)


def _price(inp: au.UprateInputs) -> dict:
    res = au.price_uprate(inp)
    return {m: res[m] for m in ac.MODES}


# ======================================================================= #
#  Sweeps
# ======================================================================= #
def run_uprate(points: int) -> dict:
    base = _base_inputs()
    base_prices = _price(base)

    sweeps = []
    tornado = {m: [] for m in ac.MODES}

    for label, (lo, hi), modes, kind in _effective_params():
        applies = set(ac.MODES) if modes is None else modes
        if kind == "ppa":
            # Contract term is discrete at 15-yr steps: sweep 15 & 30
            # only, regardless of the configured points.
            step = 15
            vals = [v for v in range(int(np.ceil(lo / step) * step), int(hi) + 1, step)]
            xs = np.array(vals, dtype=float) if vals else np.array([float(hi)])
        else:
            xs = np.linspace(lo, hi, points)
        curves = {m: [] for m in ac.MODES}
        for v in xs:
            prices = _price(apply_param(kind, base, float(v)))
            for m in ac.MODES:
                curves[m].append(prices[m])
        sweeps.append({"label": label, "xs": xs, "curves": curves, "modes": applies,
                       "kind": kind})
        for m in applies:
            tornado[m].append((label, curves[m][0], curves[m][-1]))

    return {"scenario": "uprate", "base": base, "base_prices": base_prices,
            "sweeps": sweeps, "tornado": tornado, "points": points,
            "reactor": REACTOR_TYPE, "occ_source": OCC_SOURCE,
            "total_capacity": UPRATE_CAPACITY, "dc_peak": UPRATE_DC_PEAK}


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


def _write_overview(wb, f, res, points):
    ws = wb.add_worksheet("Overview")
    ws.set_column("A:A", 34); ws.set_column("B:E", 18)
    ws.write("A1", "APEX UPRATE - Sensitivity Analysis (one-at-a-time)", f["title"])
    rows = [
        ("Generated", time.strftime("%Y-%m-%d %H:%M:%S")),
        ("Sweep points per parameter", points),
        ("Report option", "1 Unit uprated (1U), category EPU"),
        ("Reactor type", res["reactor"]),
        ("OCC source", res["occ_source"]),
        ("Uprate capacity (MWe, fixed)", res["total_capacity"]),
        ("DC peak load (MWe, fixed)", res["dc_peak"]),
        ("Prices reported", "Phased DCF prices ($/MWh, incl. storage adder)"),
    ]
    r = 2
    for k, v in rows:
        ws.write(r, 0, k, f["lbl"]); ws.write(r, 1, v); r += 1
    r += 1
    ws.write(r, 0, "Scenario (read first)", f["h1"]); r += 1
    ws.set_row(r, 60)
    ws.merge_range(r, 0, r, 4, UPRATE_SCENARIO_TEXT, f["wrap"])
    r += 2
    ws.write(r, 0, "Swept parameters", f["h1"]); r += 1
    ws.write_row(r, 0, ["Parameter", "Low", "High", "Applies to"], f["hdr"]); r += 1
    for label, (lo, hi), modes, kind in _effective_params():
        ws.write(r, 0, label, f["cell"]); ws.write(r, 1, lo, f["cell"])
        ws.write(r, 2, hi, f["cell"])
        ws.write(r, 3, "all modes" if modes is None else ", ".join(sorted(modes)), f["cell"])
        r += 1
    r += 1
    ws.write(r, 0, "Storage capital cost is swept as a multiplier on BESS overnight "
                   "CapEx: 0.5 = -50%, 1.5 = +50%.")


def _axis_min(items):
    lows = [min(lo, hi) for (_, lo, hi) in items]
    m = min(lows) if lows else 0.0
    return max(0.0, m - 0.05 * abs(m))


def _write_scenario_sheet(wb, f, res):
    title = "Uprate"
    ws = wb.add_worksheet(title)
    data_name = f"{title} Data"
    data_ws = wb.add_worksheet(data_name)
    ws.set_column("A:A", 26); ws.set_column("B:F", 13)
    data_ws.set_column("A:Z", 13)

    ws.write("A1", f"{title} - sensitivity (tornado charts, phased $/MWh)", f["title"])
    ws.write(2, 0, "Baseline price", f["h1"])
    ws.write_row(3, 0, ["", "Mode 1", "Mode 2", "Mode 3", "Mode 4"], f["hdr"])
    ws.write(4, 0, "$/MWh", f["cell"])
    for i, m in enumerate(ac.MODES):
        ws.write(4, 1 + i, res["base_prices"][m], f["num"])

    drow = 0
    chart_anchor = 6
    for mi, m in enumerate(ac.MODES):
        base_price = res["base_prices"][m]
        items = sorted(res["tornado"][m], key=lambda t: abs(t[2] - t[1]), reverse=True)

        data_ws.write(drow, 0, f"{ac.MODE_LABELS[m]} tornado", f["lbl"]); drow += 1
        data_ws.write_row(drow, 0, ["Parameter", "base_offset", "below", "above",
                                    "low $", "high $"], f["hdr"]); drow += 1
        first = drow
        for (label, lo_p, hi_p) in items:
            seg_lo, seg_hi = min(lo_p, hi_p), max(lo_p, hi_p)
            base_offset = seg_lo
            below = max(base_price - seg_lo, 0.0)
            above = max(seg_hi - base_price, 0.0)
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
        drow += 1

        chart = wb.add_chart({"type": "bar", "subtype": "stacked"})
        chart.add_series({"name": "base", "categories": [data_name, first, 0, last, 0],
                          "values": [data_name, first, 1, last, 1], "fill": {"none": True}})
        chart.add_series({"name": "below baseline", "categories": [data_name, first, 0, last, 0],
                          "values": [data_name, first, 2, last, 2], "fill": {"color": "#8FAADC"}})
        chart.add_series({"name": "above baseline", "categories": [data_name, first, 0, last, 0],
                          "values": [data_name, first, 3, last, 3], "fill": {"color": "#C55A11"}})
        chart.set_title({"name": f"{title}: {ac.MODE_LABELS[m]} (baseline {base_price:.2f})"})
        chart.set_x_axis({"name": "$/MWh", "min": _axis_min(items), "num_format": "0.00"})
        chart.set_legend({"position": "bottom", "delete_series": [0]})
        chart.set_size({"width": 520, "height": 300})
        row_anchor = chart_anchor + (mi // 2) * 16
        col_anchor = (mi % 2) * 9
        ws.insert_chart(row_anchor, col_anchor, chart)


def write_workbook(res, out_path, points):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb = xlsxwriter.Workbook(out_path)
    f = _fmts(wb)
    _write_overview(wb, f, res, points)
    _write_scenario_sheet(wb, f, res)
    wb.close()
    return out_path


# ======================================================================= #
def main(argv=None):
    global REACTOR_TYPE, OCC_SOURCE, STORAGE_ENABLED, CREDIT_TYPE

    p = argparse.ArgumentParser(prog="apex uprate-sensitivity",
                                description="APEX UPRATE sensitivity analysis (tornado charts).")
    p.add_argument("--points", type=int, default=POINTS_DEFAULT)
    p.add_argument("--out", default="APEX_Uprate_Sensitivity_results.xlsx",
                   help="output .xlsx (default: APEX_Uprate_Sensitivity_results.xlsx in the current folder)")
    # Uprate sensitivity is PWR-only (BWR is not modelled); capacity/DC peak are
    # fixed at 100 MWe for the scoped scenario, so neither is a flag.
    p.add_argument("--reactor", choices=["PWR"], default=None,
                   help="uprate sensitivity is PWR-only (BWR is not modelled)")
    p.add_argument("--occ-source", dest="occ_source", default=None)
    for kind in ("fuel", "cf", "ppa", "grid", "storage"):
        p.add_argument("--%s-lo" % kind, dest="%s_lo" % kind, type=float, default=None)
        p.add_argument("--%s-hi" % kind, dest="%s_hi" % kind, type=float, default=None)
    p.add_argument("--storage", dest="storage", action="store_true",
                   help="include the BESS storage adder (off by default, like the engine and the workbook; the dashboard passes this when BESS_ENABLED = Yes)")
    p.add_argument("--no-storage", dest="no_storage", action="store_true",
                   help="disable the BESS storage adder (omits the storage tornado bar)")
    p.add_argument("--credit-type", dest="credit_type", choices=["ITC", "PTC"], default=None,
                   help="energy-policy tax credit: ITC (default 30%%) or PTC ($30/MWh).")
    # --- Deterministic-sheet propagation (defines the tornado baseline) --- #
    p.add_argument("--unit-cap-mwe", dest="unit_cap_mwe", type=float, default=None, help="B4 per-unit capacity P")
    p.add_argument("--total-units", dest="total_units", type=int, default=None, help="B5 N units")
    p.add_argument("--refuel-cycle-mo", dest="refuel_cycle_mo", type=float, default=None, help="B7")
    p.add_argument("--refuel-outage-mo", dest="refuel_outage_mo", type=float, default=None, help="B8")
    p.add_argument("--unplanned-outage", dest="unplanned_outage", type=float, default=None, help="B9 fraction")
    p.add_argument(
    "--capacity-factor",
    dest="capacity_factor",
    type=float,
    default=None,
    help="capacity factor as a fraction; read from Uprate - PPA B11",)
    p.add_argument("--project-life-yr", dest="project_life_yr", type=int, default=None, help="B12")
    p.add_argument("--ppa-duration-yr", dest="ppa_duration_yr", type=int, default=None, help="B13 baseline PPA term")
    p.add_argument("--cop", dest="cop", type=float, default=None, help="B16 coefficient of performance")
    p.add_argument("--fom-mode", dest="fom_mode", choices=["moderate", "conservative"], default=None, help="B26 FOM change")
    p.add_argument("--fuel-mult", dest="fuel_mult", type=float, default=None, help="B29 fuel-cost-change multiplier")
    p.add_argument("--debt-share", dest="debt_share", type=float, default=None, help="B46")
    p.add_argument("--rd-nominal", dest="rd_nominal", type=float, default=None, help="B48")
    p.add_argument("--re-nominal", dest="re_nominal", type=float, default=None, help="B49")
    p.add_argument("--eq-constr-premium", dest="eq_constr_premium", type=float, default=None, help="B50")
    p.add_argument("--tax-rate", dest="tax_rate", type=float, default=None, help="B51")
    p.add_argument("--inflation", dest="inflation", type=float, default=None, help="B52")
    p.add_argument("--residual-value-pct", dest="residual_value_pct", type=float, default=None, help="B57 RV %% of TCI")
    p.add_argument("--itc-rate", dest="itc_rate", type=float, default=None, help="B69 ITC rate")
    p.add_argument("--ptc-rate", dest="ptc_rate", type=float, default=None, help="B73 PTC rate")
    p.add_argument("--gcc-base", dest="gcc_base", type=float, default=None, help="B85/1.1 grid-connection base $/kWe")
    p.add_argument("--construction-years", dest="construction_years", type=int, default=None, help="B86 baseline build years")
    p.add_argument("--grid-price", dest="grid_price", type=float, default=None, help="B169 grid electricity price baseline ($/MWh)")
    p.add_argument("--wacc-real", dest="wacc_real", type=float, default=None, help="override real WACC baseline")
    p.add_argument("--dc-cost-of-capital", dest="dc_cost_of_capital_real", type=float, default=None, help="B184 Mode-4 DC cost of capital")
    p.add_argument("--dc-ownership-share", dest="dc_ownership_share", type=float, default=None, help="B185 DC ownership share")
    # Direct cost-cell overrides typed on the Uprate sheet -> rebase the baseline.
    p.add_argument("--occ-value", dest="occ_per_kwe", type=float, default=None, help="B91 direct OCC override ($/kWe)")
    p.add_argument("--fom-value", dest="fom_per_mwh", type=float, default=None, help="B129 direct site O&M override ($/MWh)")
    p.add_argument("--fuel-value", dest="fuel_per_mwh", type=float, default=None, help="B132 direct fuel override ($/MWh, baseline)")
    p.add_argument("--vom-value", dest="vom_per_mwh", type=float, default=None,
                   help="B130 variable O&M override ($/MWh): a direct edit or EXT_VOM_ENABLED; used as entered")
    args = p.parse_args(argv)

    if args.capacity_factor is not None:
        PROP["cf_override"] = args.capacity_factor


    for k in PROP:
        v = getattr(args, k, None)
        if v is not None:
            PROP[k] = v

    # --reactor accepts PWR only (uprate is PWR-scoped); no assignment needed.
    if args.occ_source is not None: OCC_SOURCE = args.occ_source
    if args.credit_type is not None: CREDIT_TYPE = args.credit_type
    STORAGE_ENABLED = args.storage and not args.no_storage
    for kind in ("fuel", "cf", "ppa", "grid", "storage"):
        lo = getattr(args, "%s_lo" % kind); hi = getattr(args, "%s_hi" % kind)
        if lo is not None and hi is not None:
            RANGE_OVERRIDES[kind] = (lo, hi)
        elif (lo is None) != (hi is None):
            print(f"  note: ignoring --{kind}-lo/--{kind}-hi (need BOTH to override).")

    print(f"APEX UPRATE Sensitivity  (points={args.points}, reactor={REACTOR_TYPE})")
    t = time.time()
    print("  running Uprate ...", end="", flush=True)
    res = run_uprate(args.points)
    print(f" done ({time.time() - t:.1f}s)")

    out = write_workbook(res, os.path.expanduser(args.out), args.points)
    print(f"\nWrote {os.path.abspath(out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

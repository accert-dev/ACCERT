"""APEX UPRATE Uncertainty Quantification (Monte Carlo).

Companion to ``apex.analysis.uq`` (greenfield / C2N), but for the **Uprate** scenario.
This driver calls the standalone pricing model in ``apex.analysis.uprate_model`` (which gives
the same prices as the Uprate workbook and the numeric engine) instead of the
greenfield LCOE chain. Everything else -- the distribution samplers, the
six-case structure, the correlation induction, the Excel layout -- mirrors the
greenfield/C2N UQ tool so the three workbooks look and behave the same.

SCOPE (This is just an example of several Uprate cases)
    One report option only: 1 Unit uprated (1U), category EPU, reactor PWR only
    (there are no BWR values), uprate capacity and DC peak fixed at 100 MWe.

SAMPLED INPUTS (uprate-specific distribution menus)
    * OCC ($/kWe) ...... Lognormal or Uniform  (limited data -> 2 shapes only)
                         PWR 5200-7938 (APEX manual / INL 2025).
    * Total O&M ($/MWh)  Lognormal or Uniform; anchors = the moderate and
                         conservative site-average O&M levels.
    * Fuel ($/MWh) ..... Uniform / Triangular / Standard PERT / Broader PERT.
    * Real WACC ........ Standard/Broader PERT / Triangular / Uniform (same as GF).
    * Construction dur .. Discrete, {2,3,4,5,6} weights {.10,.25,.30,.25,.10}.

    All uprate cost values are already in USD2025 (see uprate_model.VINTAGE_MULT).

HOW TO RUN
    apex uprate-uq --n 10000 --out uprate_uq.xlsx
    python -m apex.analysis.uprate_uq ...   (same options)
    Options: --n --seed --out --percentile --target 
             --correlations on|off  --reactor PWR  --occ-source Default|INL2025
             --dist-occ/-om/-fuel/-wacc  --{occ,om,fuel,wacc}-{adv,mod,con}
             --mu-{occ,om}/--sigma-{occ,om}  --pmf-2 ... --pmf-6
             --capacity-over-dc-pct <%>  (0 = capacity equals DC peak; see --dc-peak)
             --dc-peak <MWe>          (default 100; stated in plain text on Inputs)

    DETERMINISTIC PROPAGATION (non-sampled inputs; unset -> model default)
        Every editable 'Uprate - PPA' cell that is not itself a sampled UQ
        variable propagates in and applies to BOTH the priced scenarios and the
        deterministic baseline, so the whole analysis tracks the deterministic
        sheet. OCC/O&M/Fuel anchors are capacity-dependent (recomputed from the
        propagated P/N and the fuel multiplier); only WACC anchors are editable.
          --unit-cap-mwe --total-units --refuel-cycle-mo --refuel-outage-mo
          --unplanned-outage --project-life-yr --ppa-duration-yr --cop
          --fom-mode moderate|conservative --fuel-mult --debt-share --rd-nominal
          --re-nominal --eq-constr-premium --tax-rate --inflation
          --residual-value-pct --itc-rate --ptc-rate --gcc-base
          --construction-years --dc-cost-of-capital --dc-ownership-share
        NOTE: the OCC/O&M/Fuel/mu/sigma anchor flags still parse for backward
        compatibility but are no longer the source of truth - those anchors are
        derived from capacity. WACC anchors remain editable.
"""

from __future__ import annotations

import argparse
import os
import time

import numpy as np
import xlsxwriter

from apex.analysis import common as ac
from apex.analysis import uprate_model as au


# ======================================================================= #
#  CONFIG  -- edit these, then re-run.
# ======================================================================= #
N_ITER_DEFAULT = 10_000
SEED_DEFAULT = 12345
CONSERVATIVE_PERCENTILE = "P90"           # P75/P80/P85/P90 (Lognormal spread)
TARGET_PRICE = 100.0
REACTOR_TYPE = "PWR"                        # PWR only (uprate UQ is scoped to PWR)
OCC_SOURCE = "Default"                      # Default or INL2025

# Scoped representative uprate scenario (data limitation): a single PWR unit,
# 1100 MWe after a 100-MWe uprate (EPU), with the data-center peak load matched
# to the uprate. Both are FIXED at 100 MWe. This is explained in plain text on
# the Overview and Inputs sheets.
UPRATE_CAPACITY = 100.0                     # MWe of added (uprate) capacity, fixed
UPRATE_DC_PEAK = 100.0                      # MWe data-center peak load, fixed
UPRATE_SCENARIO_TEXT = (
    "Scoped representative scenario (data limitation for uprate): 1 unit, PWR "
    "uprate, 1100 MWe after the uprate (an Extended Power Uprate, EPU adding "
    "100 MWe). The uprate capacity and the data-center peak load are both held "
    "fixed at 100 MWe. Only PWR is considered; there are no BWR values."
)

# Uprate distribution menus. OCC/O&M are limited to Lognormal/Uniform per the
# brief ("limited data"); fuel/WACC get the full PERT family.
UPRATE_DIST_CHOICES = {
    "occ":      ["Lognormal", "Uniform"],
    "om":       ["Lognormal", "Uniform"],
    "fuel":     ["Standard PERT", "Broader PERT", "Triangular", "Uniform"],
    "wacc":     ["Standard PERT", "Broader PERT", "Triangular", "Uniform"],
    "duration": ["Discrete"],
}
DIST = {"occ": "Lognormal", "om": "Lognormal", "fuel": "Standard PERT",
        "wacc": "Standard PERT", "duration": "Discrete"}

# --- Uprate distribution anchors ------------------------------------------- #
# Uprate UQ considers PWR only (per the scoped representative scenario); there
# are no BWR values. Anchors are distribution-type-dependent, exactly as the
# greenfield/C2N anchors are:
#   OCC ($/kWe):    Lognormal (-, 5200, 7938);  Uniform (5200, -, 7938)
#   Total O&M:      Lognormal (-, 18.44, 21.29); Uniform (18.44, -, 21.29)
#   Fuel ($/MWh):   PERT/Broader/Tri (10.01, 11.33, 12.43); Uniform (10.01,-,12.43)
#   WACC (%):       PERT/Broader/Tri (3.50, 5.50, 8.50);     Uniform (3.50,-,8.50)
# OCC/O&M offer only Lognormal or Uniform (limited data). Tuple is
# (advanced, moderate, conservative); the slot a shape does not use is None.
OCC_TABLE_A8 = (5200.0, 7938.0)       # (moderate, conservative) for lognormal
OM_TABLE_A8 = (18.44, 21.29)          # (moderate, conservative) for lognormal
FUEL_TABLE_A8 = (10.01, 11.33, 12.43)  # (advanced, moderate, conservative)
WACC_TABLE_A8 = (0.035, 0.055, 0.085)  # (advanced, moderate, conservative), fraction


def _occ_anchors(dist: str) -> tuple:
    """(adv, mod, con) OCC $/kWe for the chosen uprate OCC shape."""
    mod, con = OCC_TABLE_A8
    if dist.strip().lower() == "uniform":
        return (mod, None, con)        # Uniform: advanced = 5200, conservative = 7938
    return (None, mod, con)            # Lognormal: moderate 5200, conservative 7938


def _wacc_anchors(dist: str) -> tuple:
    """(adv, mod, con) real WACC (fraction) for the chosen shape."""
    adv, mod, con = WACC_TABLE_A8
    if dist.strip().lower() == "uniform":
        return (adv, None, con)
    return (adv, mod, con)

# Construction-duration PMF for uprate (user brief): discrete {2..6}.
UPRATE_DURATION_PMF = dict(au.UPRATE_DURATION_PMF)   # {2:.10,3:.25,4:.30,5:.25,6:.10}

# Correlations among sampled inputs (Accumulated case only).
CORRELATIONS_ON = True
CORRELATIONS = {("occ", "duration"): 0.5, ("duration", "wacc"): 0.3, ("occ", "wacc"): 0.4}

# Overrides driven from the dashboard's editable cells.
ANCHOR_OVERRIDES: dict[str, dict[str, float]] = {}
LOGNORMAL_OVERRIDES: dict[str, dict[str, float]] = {}
PMF_OVERRIDE: dict[int, float] = {}

UQ_CASES = ["OCC", "O&M", "Fuel", "Duration", "WACC", "Accumulated"]
CASE_INPUT = {"OCC": "occ", "O&M": "om", "Fuel": "fuel",
              "Duration": "duration", "WACC": "wacc"}

STORAGE_ENABLED = False                     # off by default; --storage (dashboard: BESS_ENABLED = "Yes")
CREDIT_TYPE = "ITC"                         # energy policy: "ITC" or "PTC"

# Deterministic-sheet DIRECT overrides of the three SAMPLED cost inputs. OCC / site
# O&M / fuel are UQ-sampled, so a value the user types directly onto the 'Uprate -
# PPA' sheet (B91 OCC, B129 site O&M, B132 fuel) must NOT enter the sampled columns
# (UQ owns those). It must, however, propagate to the DETERMINISTIC baseline row so
# that row matches the deterministic sheet - the same propagation principle used for
# every other input. These feed ONLY _inputs_for() on the deterministic path.
# None -> the sampled central / module default stands (no direct override typed).
DET_OCC_OVERRIDE: float | None = None       # B91  OCC $/kWe (typed over the formula)
DET_OM_OVERRIDE: float | None = None        # B129 site O&M $/MWh (typed over formula)
DET_FUEL_OVERRIDE: float | None = None       # B132 fuel $/MWh (typed over formula)

# Deterministic-sheet propagation: every editable 'Uprate - PPA' input that is
# NOT itself a sampled UQ variable flows in here and is applied to BOTH the
# priced scenarios and the deterministic baseline. Each value is None until the
# dashboard propagates it; None -> the uprate_model module default is used. The
# sampled inputs (OCC, O&M, fuel, WACC, construction duration) are deliberately
# ABSENT here so UQ owns them.
PROP: dict[str, float | int | str | None] = {
    "unit_cap_mwe": None,        # B4  pre-uprate per-unit capacity P
    "total_units": None,         # B5  N units at site
    "refuel_cycle_mo": None,     # B7
    "refuel_outage_mo": None,    # B8
    "unplanned_outage": None,    # B9
    "cf_override": None,         # Capacity factor from Uprate - PPA
    "project_life_yr": None,     # B12
    "ppa_duration_yr": None,     # B13
    "cop": None,                 # B16 coefficient of performance
    "fom_mode": None,            # B26 FOM change -> "moderate"/"conservative"
    "fuel_mult": None,           # B29 fuel-cost-change multiplier (e.g. 1.05)
    "debt_share": None,          # B46
    "rd_nominal": None,          # B48
    "re_nominal": None,          # B49
    "eq_constr_premium": None,   # B50
    "tax_rate": None,            # B51
    "inflation": None,           # B52
    "residual_value_pct": None,  # B57
    "itc_rate": None,            # B69
    "ptc_rate": None,            # B73
    "gcc_base": None,            # B85 (deterministic cell is already x1.1; pass base)
    "construction_years": None,  # B86 deterministic build years (UQ samples duration;
                                 #     baseline uses this unless duration case active)
    "grid_price": None,          # B169 grid electricity price (Mode-3 export credit)
    "dc_cost_of_capital_real": None,  # B184 Mode-4 Mankala DC cost of capital
    "dc_ownership_share": None,  # B185 DC ownership share (Mode-4 blend)
    "vom_per_mwh": None,         # B130 variable O&M $/MWh (direct edit or EXT_VOM); not sampled
}


def _canonical_dist(input_key: str, name: str) -> str:
    for choice in UPRATE_DIST_CHOICES[input_key]:
        if choice.lower() == name.strip().lower():
            return choice
    raise SystemExit("Invalid distribution %r for uprate %s. Choices: %s"
                     % (name, input_key, ", ".join(UPRATE_DIST_CHOICES[input_key])))


# ======================================================================= #
#  Anchors / distributions
# ======================================================================= #
def _om_anchors(dist: str) -> tuple:
    """(adv, mod, con) total O&M $/MWh for the chosen shape."""
    mod, con = OM_TABLE_A8
    if dist.strip().lower() == "uniform":
        return (mod, None, con)        # Uniform: advanced 18.44, conservative 21.29
    return (None, mod, con)            # Lognormal: moderate 18.44, conservative 21.29


def _fuel_anchors(dist: str) -> tuple:
    """(adv, mod, con) fuel $/MWh for the chosen shape."""
    adv, mod, con = FUEL_TABLE_A8
    if dist.strip().lower() == "uniform":
        return (adv, None, con)
    return (adv, mod, con)


def _build_anchors() -> dict:
    a = {
        "occ": _occ_anchors(DIST["occ"]),
        "om": _om_anchors(DIST["om"]),
        "fuel": _fuel_anchors(DIST["fuel"]),
        "wacc": _wacc_anchors(DIST["wacc"]),
        "pmf": dict(PMF_OVERRIDE) if PMF_OVERRIDE else dict(UPRATE_DURATION_PMF),
    }
    # apply dashboard anchor overrides (None slots preserved unless supplied)
    for key in ("occ", "om", "fuel", "wacc"):
        ov = ANCHOR_OVERRIDES.get(key)
        if ov:
            x, y, z = a[key]
            a[key] = (
                float(ov["a"]) if ov.get("a") is not None else x,
                float(ov["m"]) if ov.get("m") is not None else y,
                float(ov["b"]) if ov.get("b") is not None else z,
            )
    return a


_PROP_FLOAT_KEYS = (
    "unit_cap_mwe", "refuel_cycle_mo", "refuel_outage_mo", "unplanned_outage", "cf_override",
    "cop", "fuel_mult", "debt_share", "rd_nominal", "re_nominal",
    "eq_constr_premium", "tax_rate", "inflation", "residual_value_pct",
    "itc_rate", "ptc_rate", "gcc_base", "grid_price", "dc_cost_of_capital_real",
    "dc_ownership_share", "vom_per_mwh",
)
_PROP_INT_KEYS = ("total_units", "project_life_yr", "ppa_duration_yr")


def _prop_kwargs() -> dict:
    """Propagated deterministic inputs that are not sampled -> UprateInputs kwargs.

    Unset (None) entries are omitted so the uprate_model module default stands.
    """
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


def _inputs_for(*, occ=None, om=None, fuel=None, duration=None, wacc=None) -> au.UprateInputs:
    """Build an UprateInputs for one sampled scenario (unset -> model default).

    Propagated deterministic inputs (PROP) are applied first; the sampled
    arguments then override their own variables so UQ owns them.
    """
    # Scoped representative scenario (data limitation): uprate capacity and DC
    # peak are BOTH fixed at 100 MWe. PWR only. See the plain-text note on the
    # Overview / Inputs sheets.
    kw = dict(reactor_type=REACTOR_TYPE, occ_source=OCC_SOURCE,
              dc_peak_mwe=UPRATE_DC_PEAK, uprate_capacity_mwe=UPRATE_CAPACITY,
              bess_enabled=STORAGE_ENABLED, credit_type=CREDIT_TYPE)
    kw.update(_prop_kwargs())
    if occ is not None:
        kw["occ_per_kwe"] = float(occ)
    if om is not None:
        kw["fom_per_mwh"] = float(om)
    if fuel is not None:
        kw["fuel_per_mwh"] = float(fuel)
    if duration is not None:
        kw["construction_years"] = int(round(float(duration)))
    if wacc is not None:
        kw["wacc_real"] = float(wacc)
    return au.UprateInputs(**kw)


def _lognormal_override(key: str):
    ov = LOGNORMAL_OVERRIDES.get(key)
    if ov and ov.get("mu") is not None and ov.get("sigma") is not None:
        return float(ov["mu"]), float(ov["sigma"])
    return None, None


def _draw_marginals(anchors, n, rng):
    z_p = ac.Z_FOR_PERCENTILE[CONSERVATIVE_PERCENTILE]
    occ_a, occ_m, occ_b = anchors["occ"]
    om_a, om_m, om_b = anchors["om"]
    fuel_a, fuel_m, fuel_b = anchors["fuel"]
    wacc_a, wacc_m, wacc_b = anchors["wacc"]
    occ_mu, occ_sig = _lognormal_override("occ")
    om_mu, om_sig = _lognormal_override("om")
    return {
        "occ": ac.sample_by_dist(DIST["occ"], occ_a, occ_m, occ_b, n, rng, z_p=z_p,
                                 mu=occ_mu, sigma=occ_sig),
        "om": ac.sample_by_dist(DIST["om"], om_a, om_m, om_b, n, rng, z_p=z_p,
                                mu=om_mu, sigma=om_sig),
        "fuel": ac.sample_by_dist(DIST["fuel"], fuel_a, fuel_m, fuel_b, n, rng, z_p=z_p),
        "wacc": ac.sample_by_dist(DIST["wacc"], wacc_a, wacc_m, wacc_b, n, rng, z_p=z_p),
        "duration": ac.sample_discrete(anchors["pmf"], n, rng),
    }


def _evaluate_columns(cols, n):
    prices = {m: np.empty(n) for m in ac.MODES}
    for i in range(n):
        res = au.price_uprate(_inputs_for(
            occ=cols["occ"][i], om=cols["om"][i], fuel=cols["fuel"][i],
            duration=cols["duration"][i], wacc=cols["wacc"][i]))
        for m in ac.MODES:
            prices[m][i] = res[m]
    return prices


def _scenario_values(det_res: dict) -> dict:
    """The scenario's own (deterministic) value of each UQ input, read from the
    priced Deterministic row. In a one-variable case the inputs that are not
    varied are held at these values, so the case is centred on the deterministic
    scenario rather than on the distribution anchors."""
    return {"occ": det_res["occ_per_kwe"],
            "om": det_res["est_site_om"],
            "fuel": det_res["fuel_per_mwh"],
            "wacc": det_res["wacc_real"],
            "duration": det_res["construction_years"]}


def run_uprate(n: int, rng: np.random.Generator) -> dict:
    anchors = _build_anchors()
    # Deterministic row first: apply any DIRECT cost-cell overrides typed on the
    # Uprate sheet (OCC/O&M/fuel) so this row matches the deterministic sheet.
    det_inp = _inputs_for(occ=DET_OCC_OVERRIDE, om=DET_OM_OVERRIDE, fuel=DET_FUEL_OVERRIDE)
    det_res = au.price_uprate(det_inp)
    det = {m: det_res[m] for m in ac.MODES}
    # Non-varied inputs are held at the scenario's deterministic values.
    base_vals = _scenario_values(det_res)
    marg = _draw_marginals(anchors, n, rng)

    cases, case_stats = {}, {}
    for case, inp in CASE_INPUT.items():
        cols = {k: np.full(n, base_vals[k], dtype=float) for k in ac.UQ_INPUTS}
        cols[inp] = marg[inp]
        prices = _evaluate_columns(cols, n)
        cases[case] = prices
        case_stats[case] = {m: ac.summary_stats(prices[m], TARGET_PRICE) for m in ac.MODES}

    acc_cols = {k: np.array(marg[k], dtype=float) for k in ac.UQ_INPUTS}
    corr = CORRELATIONS if CORRELATIONS_ON else {}
    acc_cols = ac.induce_rank_correlation(acc_cols, corr, rng)
    acc_prices = _evaluate_columns(acc_cols, n)
    cases["Accumulated"] = acc_prices
    case_stats["Accumulated"] = {m: ac.summary_stats(acc_prices[m], TARGET_PRICE) for m in ac.MODES}

    z_p = ac.Z_FOR_PERCENTILE[CONSERVATIVE_PERCENTILE]
    params = {}
    for key in ("occ", "om", "fuel", "wacc"):
        a, m, b = anchors[key]
        mu, sig = _lognormal_override(key) if key in ("occ", "om") else (None, None)
        params[key] = ac.dist_params(DIST[key], a, m, b, z_p=z_p, mu=mu, sigma=sig)
    params["duration"] = ac.dist_params("Discrete", 0, 0, 0, pmf=anchors["pmf"])

    return {"scenario": "uprate", "n": n, "cases": cases, "case_stats": case_stats,
            "deterministic": det, "anchors": anchors, "dist": dict(DIST),
            "params": params, "reactor": REACTOR_TYPE, "occ_source": OCC_SOURCE,
            "total_capacity": UPRATE_CAPACITY, "dc_peak": UPRATE_DC_PEAK}


# ======================================================================= #
#  Excel output  (mirrors apex.analysis.uq's layout)
# ======================================================================= #
def _fmts(wb):
    return {
        "title": wb.add_format({"bold": True, "font_size": 15}),
        "h1": wb.add_format({"bold": True, "font_size": 12, "font_color": "#1F3864"}),
        "hdr": wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "border": 1, "align": "center", "valign": "vcenter"}),
        "cell": wb.add_format({"border": 1}),
        "num": wb.add_format({"border": 1, "num_format": "0.00"}),
        "num3": wb.add_format({"border": 1, "num_format": "0.000"}),
        "pct": wb.add_format({"border": 1, "num_format": "0.0%"}),
        "lbl": wb.add_format({"bold": True}),
        "wrap": wb.add_format({"text_wrap": True, "valign": "top"}),
    }


def _write_overview(wb, f, res, n, seed):
    ws = wb.add_worksheet("Overview")
    ws.set_column("A:A", 40); ws.set_column("B:F", 16)
    ws.write("A1", "APEX UPRATE - Uncertainty Quantification (Monte Carlo)", f["title"])
    rows = [
        ("Generated", time.strftime("%Y-%m-%d %H:%M:%S")),
        ("Monte Carlo scenarios (N)", n),
        ("RNG seed", seed),
        ("Report option", "1 Unit uprated (1U), category EPU"),
        ("Reactor type", res["reactor"]),
        ("OCC source", res["occ_source"]),
        ("Uprate capacity (MWe, fixed)", res["total_capacity"]),
        ("DC peak load (MWe, fixed)", res["dc_peak"]),
        ("Conservative anchor percentile (Lognormal)", CONSERVATIVE_PERCENTILE),
        ("Target price for P(>target), $/MWh", TARGET_PRICE),
        ("Input correlations", "ON" if CORRELATIONS_ON else "OFF"),
        ("Prices reported", "Phased DCF prices ($/MWh, incl. storage adder)"),
    ]
    r = 2
    for k, v in rows:
        ws.write(r, 0, k, f["lbl"]); ws.write(r, 1, v); r += 1
    r += 1
    ws.write(r, 0, "Scenario (read first)", f["h1"]); r += 1
    ws.write(r, 0, UPRATE_SCENARIO_TEXT, f["wrap"])
    ws.set_row(r, 60)
    ws.merge_range(r, 0, r, 5, UPRATE_SCENARIO_TEXT, f["wrap"]); r += 2
    ws.write(r, 0, "Method notes", f["h1"]); r += 1
    for line in (
        "- Uprate pricing uses the standalone phased-DCF model apex.analysis.uprate_model,",
        "  which gives the same prices as the Uprate workbook and the numeric engine.",
        "- All uprate cost values are already in USD2025 (no vintage re-scaling).",
        "- OCC and Total O&M offer Lognormal or Uniform only (limited data).",
        "- O&M anchors are the moderate and conservative site-average O&M values.",
        "- Construction duration is discrete on {2,3,4,5,6} years.",
        "- ITC enters via the ProFinFactor; Residual Value credits Modes 2 & 3.",
        "- A battery-storage (BESS) adder is included in every mode's price.",
        "- Correlations apply to the Accumulated case only.",
    ):
        ws.write(r, 0, line); r += 1


def _write_inputs_sheet(wb, f, res):
    ws = wb.add_worksheet("Uprate Inputs")
    ws.set_column("A:A", 40); ws.set_column("B:E", 16)
    ws.write("A1", "Uprate - uncertainty inputs (as used)", f["title"])
    a = res["anchors"]
    r = 2
    ws.write(r, 0, "Scenario (read first)", f["h1"]); r += 1
    ws.set_row(r, 60)
    ws.merge_range(r, 0, r, 4, UPRATE_SCENARIO_TEXT, f["wrap"]); r += 2
    ws.write(r, 0, "Plant / report option", f["h1"]); r += 1
    # WACC is a SAMPLED UQ input (see the anchor table below) so no deterministic
    # WACC is shown here; PPA duration and learning rate are intentionally hidden
    # on the UQ inputs page.
    for k, v in (("Report option", "1 Unit uprated (1U), EPU"),
                 ("Reactor type", res["reactor"]),
                 ("OCC source", res["occ_source"]),
                 ("Uprate capacity (MWe, fixed)", res["total_capacity"]),
                 ("DC peak load (MWe, fixed)", res["dc_peak"])):
        ws.write(r, 0, k, f["lbl"]); ws.write(r, 1, v); r += 1
    r += 1

    ws.write(r, 0, "Distribution anchors & chosen shape", f["h1"]); r += 1
    ws.write(r, 0, "Lognormal is a 2-parameter shape: only Moderate (= median) and "
                   "Conservative (= upper) are used; the Advanced/Min cell is left "
                   "blank. All other shapes use all three anchors. For O&M the "
                   "moderate and conservative values are the site-average O&M levels.")
    r += 1
    ws.write_row(r, 0, ["Input", "Advanced/Min", "Moderate/Mode",
                        "Conservative/Max", "Distribution"], f["hdr"]); r += 1
    r = ac.write_anchor_row(ws, f, r, "OCC first-unit ($/kWe)", res["dist"]["occ"],
                            a["occ"], num_fmt="num")
    r = ac.write_anchor_row(ws, f, r, "Total O&M ($/MWh) [moderate / conservative]",
                            res["dist"]["om"], a["om"], num_fmt="num3")
    r = ac.write_anchor_row(ws, f, r, "Fuel ($/MWh)", res["dist"]["fuel"],
                            a["fuel"], num_fmt="num3")
    r = ac.write_anchor_row(ws, f, r, "Real WACC", res["dist"]["wacc"],
                            a["wacc"], num_fmt="num3")
    r += 1

    ws.write(r, 0, "Construction-duration PMF (discrete: {2,3,4,5,6} yr)", f["h1"]); r += 1
    ws.write_row(r, 0, ["Years", "Probability"], f["hdr"]); r += 1
    for yr in sorted(a["pmf"]):
        ws.write(r, 0, yr, f["cell"]); ws.write(r, 1, a["pmf"][yr], f["pct"]); r += 1
    r += 2

    ws.write(r, 0, "Distribution parameters (derived from the anchors)", f["h1"]); r += 1
    ws.write_row(r, 0, ["Input", "Distribution", "Native parameters",
                        "Mean", "SD", "Min (~p1)", "Max (~p99)"], f["hdr"]); r += 1
    labels = {"occ": "OCC first-unit ($/kWe)", "om": "Total O&M ($/MWh)",
              "fuel": "Fuel ($/MWh)", "wacc": "Real WACC",
              "duration": "Construction duration (yr)"}
    for key in ("occ", "om", "fuel", "wacc", "duration"):
        p = res["params"][key]
        native = "; ".join("%s=%.4g" % (nm, val) for nm, val in p["native"])
        dist_name = "Discrete" if key == "duration" else res["dist"][key]
        ws.write(r, 0, labels[key], f["cell"]); ws.write(r, 1, dist_name, f["cell"])
        ws.write(r, 2, native, f["cell"]); ws.write(r, 3, p["mean"], f["num"])
        ws.write(r, 4, p["sd"], f["num"]); ws.write(r, 5, p["min"], f["num"])
        ws.write(r, 6, p["max"], f["num"]); r += 1
    ws.set_column("C:C", 42); r += 1
    ws.write(r, 0, "Lognormal spread (if used) set by Conservative = %s (z=%.3f)."
             % (CONSERVATIVE_PERCENTILE, ac.Z_FOR_PERCENTILE[CONSERVATIVE_PERCENTILE]))




def _write_results_sheet(wb, f, res):
    title = "Uprate"
    ws = wb.add_worksheet("Uprate Results")
    data_name = "Uprate Data"
    data_ws = wb.add_worksheet(data_name)
    data_ws.set_column("A:AZ", 12)
    ws.set_column("A:A", 24)
    ws.set_column("B:I", 12)

    ws.write("A1", f"{title} - price distributions ($/MWh, phased)", f["title"])
    ws.write("A2", "Individual cases vary ONE input; Accumulated varies all. "
                   "Charts below are shown for all four pricing modes.", f["lbl"])

    # ---- statistics table: 6 cases x 4 modes (unchanged from before) ----
    metrics = ["P10", "P50", "Mean", "P90", "Std", "Min", "Max", "P_gt_target"]
    headers = ["Case / Mode", "P10", "P50", "Mean", "P90", "Std", "Min", "Max",
               f"P (>${TARGET_PRICE:.0f})"]
    r = 3
    for case in UQ_CASES:
        ws.write(r, 0, case, f["h1"]); r += 1
        ws.write_row(r, 0, headers, f["hdr"]); r += 1
        for m in ac.MODES:
            s = res["case_stats"][case][m]
            ws.write(r, 0, ac.MODE_LABELS[m], f["cell"])
            for c, met in enumerate(metrics, start=1):
                fmt = f["pct"] if met == "P_gt_target" else f["num"]
                ws.write(r, c, s[met], fmt)
            r += 1
        r += 1
    ws.write(r, 0, "Deterministic", f["lbl"])
    for i, m in enumerate(ac.MODES):
        ws.write(r, 1 + i, res["deterministic"][m], f["num"])
    ws.write(r, 5, "<- standalone uprate model", f["lbl"])
    r += 1
    ws.write(r, 0, "In each single-input case the other inputs are held at this scenario's "
                   "deterministic values (the values behind the Deterministic row).")
    r += 1
    ws.write(r, 0, "The varied input is drawn from its distribution, whose centre is the "
                   "literature anchor (e.g. real WACC 3.5/5.5/8.5 %) rather than the "
                   "scenario value, so a case's P50 can differ from the Deterministic row.")

    # ---- charts for ALL four modes (one shared helper in common.py) ----
    ac.write_mode_charts(wb, ws, data_ws, data_name, title, res,
                         UQ_CASES, start_row=r + 3)



def write_workbook(res, out_path, n, seed):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb = xlsxwriter.Workbook(out_path)
    f = _fmts(wb)
    _write_overview(wb, f, res, n, seed)
    _write_inputs_sheet(wb, f, res)
    _write_results_sheet(wb, f, res)
    wb.close()
    return out_path


# ======================================================================= #
def main(argv=None):
    global CONSERVATIVE_PERCENTILE, TARGET_PRICE
    global CORRELATIONS_ON, OCC_SOURCE
    global STORAGE_ENABLED, CREDIT_TYPE
    global DET_OCC_OVERRIDE, DET_OM_OVERRIDE, DET_FUEL_OVERRIDE

    p = argparse.ArgumentParser(prog="apex uprate-uq",
                                description="APEX UPRATE uncertainty quantification (Monte Carlo).")
    p.add_argument("--n", type=int, default=N_ITER_DEFAULT)
    p.add_argument("--seed", type=int, default=SEED_DEFAULT)
    p.add_argument("--out", default="APEX_Uprate_UQ_results.xlsx",
                   help="output .xlsx (default: APEX_Uprate_UQ_results.xlsx in the current folder)")
    p.add_argument("--percentile", choices=list(ac.Z_FOR_PERCENTILE), default=None)
    p.add_argument("--target", type=float, default=None)
    p.add_argument("--correlations", choices=["on", "off"], default=None)
    # Uprate UQ is scoped to PWR only; --reactor accepts PWR for compatibility.
    p.add_argument("--reactor", choices=["PWR"], default=None,
                   help="uprate UQ is PWR-only (BWR is not modelled)")
    p.add_argument("--occ-source", dest="occ_source", default=None,
                   help="Default or INL2025 (OCC table source)")
    p.add_argument("--dist-occ", dest="dist_occ", default=None)
    p.add_argument("--dist-om", dest="dist_om", default=None)
    p.add_argument("--dist-fuel", dest="dist_fuel", default=None)
    p.add_argument("--dist-wacc", dest="dist_wacc", default=None)
    p.add_argument("--corr-occ-duration", dest="corr_occ_duration", type=float, default=None)
    p.add_argument("--corr-occ-wacc", dest="corr_occ_wacc", type=float, default=None)
    p.add_argument("--corr-duration-wacc", dest="corr_duration_wacc", type=float, default=None)
    for key in ("occ", "om", "fuel", "wacc"):
        p.add_argument("--%s-adv" % key, dest="%s_adv" % key, type=float, default=None)
        p.add_argument("--%s-mod" % key, dest="%s_mod" % key, type=float, default=None)
        p.add_argument("--%s-con" % key, dest="%s_con" % key, type=float, default=None)
    for key in ("occ", "om"):
        p.add_argument("--mu-%s" % key, dest="mu_%s" % key, type=float, default=None)
        p.add_argument("--sigma-%s" % key, dest="sigma_%s" % key, type=float, default=None)
    for yr in range(2, 7):
        p.add_argument("--pmf-%d" % yr, dest="pmf_%d" % yr, type=float, default=None,
                       help="probability of a %d-year build (duration PMF override)" % yr)
    p.add_argument("--storage", dest="storage", action="store_true",
                   help="include the BESS storage adder (off by default, like the engine and the workbook; the dashboard passes this when BESS_ENABLED = Yes)")
    p.add_argument("--no-storage", dest="no_storage", action="store_true",
                   help="disable the BESS storage adder in the priced results")
    p.add_argument("--credit-type", dest="credit_type", choices=["ITC", "PTC"], default=None,
                   help="energy-policy tax credit: ITC (default 30%%) or PTC ($30/MWh).")
    # --- Direct overrides of the SAMPLED cost inputs (deterministic baseline only) --- #
    # A value typed directly onto the Uprate sheet over the formula; propagates to the
    # Deterministic row (NOT the sampled columns - UQ owns OCC/O&M/fuel sampling).
    p.add_argument("--occ-value", dest="occ_value", type=float, default=None,
                   help="B91 direct OCC override ($/kWe) -> deterministic row only")
    p.add_argument("--fom-value", dest="fom_value", type=float, default=None,
                   help="B129 direct site O&M override ($/MWh) -> deterministic row only")
    p.add_argument("--vom-value", dest="vom_per_mwh", type=float, default=None,
                   help="B130 variable O&M override ($/MWh): a direct edit or EXT_VOM_ENABLED; used as entered")
    p.add_argument("--fuel-value", dest="fuel_value", type=float, default=None,
                   help="B132 direct fuel override ($/MWh) -> deterministic row only")
    # --- Deterministic-sheet propagation (non-sampled inputs; B-cell in help) --- #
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
    p.add_argument("--ppa-duration-yr", dest="ppa_duration_yr", type=int, default=None, help="B13")
    p.add_argument("--cop", dest="cop", type=float, default=None, help="B16 coefficient of performance")
    p.add_argument("--fom-mode", dest="fom_mode", choices=["moderate", "conservative"], default=None, help="B26 FOM change")
    p.add_argument("--fuel-mult", dest="fuel_mult", type=float, default=None, help="B29 fuel-cost-change multiplier")
    p.add_argument("--debt-share", dest="debt_share", type=float, default=None, help="B46")
    p.add_argument("--rd-nominal", dest="rd_nominal", type=float, default=None, help="B48 cost of debt (nominal)")
    p.add_argument("--re-nominal", dest="re_nominal", type=float, default=None, help="B49 cost of equity (nominal)")
    p.add_argument("--eq-constr-premium", dest="eq_constr_premium", type=float, default=None, help="B50")
    p.add_argument("--tax-rate", dest="tax_rate", type=float, default=None, help="B51")
    p.add_argument("--inflation", dest="inflation", type=float, default=None, help="B52")
    p.add_argument("--residual-value-pct", dest="residual_value_pct", type=float, default=None, help="B57 RV %% of TCI")
    p.add_argument("--itc-rate", dest="itc_rate", type=float, default=None, help="B69 ITC rate")
    p.add_argument("--ptc-rate", dest="ptc_rate", type=float, default=None, help="B73 PTC rate")
    p.add_argument("--gcc-base", dest="gcc_base", type=float, default=None, help="B85/1.1 grid-connection base $/kWe")
    p.add_argument("--construction-years", dest="construction_years", type=int, default=None, help="B86 baseline build years")
    p.add_argument("--grid-price", dest="grid_price", type=float, default=None, help="B169 grid electricity price ($/MWh)")
    p.add_argument("--dc-cost-of-capital", dest="dc_cost_of_capital_real", type=float, default=None, help="B184 Mode-4 DC cost of capital")
    p.add_argument("--dc-ownership-share", dest="dc_ownership_share", type=float, default=None, help="B185 DC ownership share")
    args = p.parse_args(argv)
    if args.n < 2:
        p.error("--n must be at least 2 (the sample standard deviation needs two or more scenarios)")
    if args.capacity_factor is not None:
        PROP["cf_override"] = args.capacity_factor

    STORAGE_ENABLED = args.storage and not args.no_storage
    if args.credit_type is not None: CREDIT_TYPE = args.credit_type

    # Direct cost-cell overrides (deterministic baseline only; sampled columns unaffected)
    if args.occ_value is not None: DET_OCC_OVERRIDE = float(args.occ_value)
    if args.fom_value is not None: DET_OM_OVERRIDE = float(args.fom_value)
    if args.fuel_value is not None: DET_FUEL_OVERRIDE = float(args.fuel_value)

    # Propagated deterministic inputs -> PROP (None stays None = module default).
    for k in PROP:
        v = getattr(args, k, None)
        if v is not None:
            PROP[k] = v

    if args.percentile is not None: CONSERVATIVE_PERCENTILE = args.percentile
    if args.target is not None: TARGET_PRICE = args.target
    if args.correlations is not None: CORRELATIONS_ON = (args.correlations == "on")
    # --reactor only accepts PWR (uprate UQ is PWR-only); no assignment needed.
    if args.occ_source is not None: OCC_SOURCE = args.occ_source
    for key, val in (("occ", args.dist_occ), ("om", args.dist_om),
                     ("fuel", args.dist_fuel), ("wacc", args.dist_wacc)):
        if val is not None:
            DIST[key] = _canonical_dist(key, val)
    if args.corr_occ_duration is not None: CORRELATIONS[("occ", "duration")] = args.corr_occ_duration
    if args.corr_occ_wacc is not None: CORRELATIONS[("occ", "wacc")] = args.corr_occ_wacc
    if args.corr_duration_wacc is not None: CORRELATIONS[("duration", "wacc")] = args.corr_duration_wacc
    for key in ("occ", "om", "fuel", "wacc"):
        ov = {}
        if getattr(args, "%s_adv" % key) is not None: ov["a"] = getattr(args, "%s_adv" % key)
        if getattr(args, "%s_mod" % key) is not None: ov["m"] = getattr(args, "%s_mod" % key)
        if getattr(args, "%s_con" % key) is not None: ov["b"] = getattr(args, "%s_con" % key)
        if ov: ANCHOR_OVERRIDES[key] = ov
    for key in ("occ", "om"):
        mu = getattr(args, "mu_%s" % key); sig = getattr(args, "sigma_%s" % key)
        if mu is not None and sig is not None:
            LOGNORMAL_OVERRIDES[key] = {"mu": mu, "sigma": sig}
        elif (mu is not None) ^ (sig is not None):
            print("  NOTE: both --mu-%s and --sigma-%s needed; ignoring partial." % (key, key))
    pmf_ov = {}
    for yr in range(2, 7):
        pv = getattr(args, "pmf_%d" % yr)
        if pv is not None and pv > 0:
            pmf_ov[yr] = float(pv)
    if pmf_ov:
        total = sum(pmf_ov.values())
        if abs(total - 1.0) > 1e-6:
            raise SystemExit(
                "Construction-duration probabilities must sum to 1 (got %.4f over "
                "years %s). Fix the duration PMF cells so they add to 1 (100%%)."
                % (total, sorted(pmf_ov)))
        PMF_OVERRIDE.update(pmf_ov)

    print(f"APEX UPRATE UQ  (N={args.n}, seed={args.seed}, reactor={REACTOR_TYPE}, "
          f"percentile={CONSERVATIVE_PERCENTILE}, target={TARGET_PRICE})")
    print("  distributions: " + ", ".join("%s=%s" % (k.upper(), DIST[k])
                                           for k in ("occ", "om", "fuel", "wacc")))
    rng = np.random.default_rng(args.seed)
    t = time.time()
    print("  running Uprate ...", end="", flush=True)
    res = run_uprate(args.n, rng)
    acc = res["case_stats"]["Accumulated"]
    print(f" done ({time.time() - t:.1f}s)  "
          + "  ".join("%s P50=%.1f" % (m.upper(), acc[m]["P50"]) for m in ac.MODES))

    out = write_workbook(res, os.path.expanduser(args.out), args.n, args.seed)
    print(f"\nWrote {os.path.abspath(out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

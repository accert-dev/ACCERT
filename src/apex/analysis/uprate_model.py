"""Standalone Uprate PPA pricing model (phased DCF), for UQ + sensitivity.

WHY THIS FILE EXISTS
--------------------
The UQ and sensitivity tools for Uprate were built on this standalone model
before the numeric Uprate engine (``apex.scenarios.uprate`` /
``apex.run_uprate``) existed on main. It reimplements the Uprate pricing chain
in plain Python for the scoped case below and gives the same prices as the
Uprate workbook and the numeric engine (with storage on or off). It is kept for
now; moving the Uprate UQ/sensitivity onto the numeric engine is planned. It
reproduces the **Effective Phased (DCF)** numbers that the deterministic uprate
report cells display (DCF_1U!B9/B11/B13 + the Mode-4 blend), i.e. the year-by-year
NPV-levelized chain, not the closed-form "Standard" FCR path.

SCOPE (Deliberately bounded)
------------------------------------------------------------
* One report option only: **1 Unit uprated (1U)**, category **EPU**.
* Reactor type: **PWR** (the UQ/sensitivity scope; the model itself also
  accepts BWR).
* Cost vintage: user-supplied values (OCC table, overrides) are USD2025 and
  used as entered; the built-in USD2022 base constants (GCC, VOM, fuel, site
  O&M coefficient, storage costs) are escalated x1.1 (``VINTAGE_MULT``).

The only thing imported from ``src/apex`` is the OCC-table lookup
``uprate_occ_per_kwe`` (which *is* implemented) -- everything else is local.

Validated against the Uprate workbook (``src/apex/excel/legacy/uprate.py``)
and the numeric engine (``src/apex/scenarios/uprate.py``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

# The ONLY implemented piece of the uprate scenario we may call.
from apex.scenarios.uprate import uprate_occ_per_kwe


# --------------------------------------------------------------------------- #
#  Constants (from legacy uprate.py; USD2025 unless noted)
# --------------------------------------------------------------------------- #

# Vintage multiplier. The legacy workbook multiplies its USD2022 *base* cost
# values (GCC, VOM, fuel, FOM coefficient) by 1.1 to reach USD2025. Those base
# constants below are the USD2022 figures, so the default path applies 1.10 to
# reproduce the legacy USD2025 numbers exactly.
#
# The user's rule -- "for Uprate all cost values are already in 2025 USD, use as
# is" -- applies to values the *user supplies* (``occ_per_kwe``, ``fuel_per_mwh``,
# ``fom_per_mwh`` overrides, and the OCC table values, which are already labelled
# USD2025). Those are taken verbatim and are NOT re-multiplied. Only the built-in
# USD2022 base constants are escalated by this factor.
VINTAGE_MULT = 1.10

# Financial (legacy defaults)
DEBT_SHARE = 0.80
RD_NOMINAL = 0.075          # cost of debt (nominal)
RE_NOMINAL = 0.10           # cost of equity (nominal)
EQ_CONSTR_PREMIUM = 0.02    # equity premium during construction
TAX_RATE = 0.257
INFLATION = 0.025

# MACRS depreciation schedules
MACRS_5YR = (0.20, 0.32, 0.192, 0.1152, 0.1152, 0.0576)
MACRS_15YR = (0.050, 0.095, 0.0855, 0.077, 0.0693, 0.0623, 0.059, 0.059,
              0.0591, 0.059, 0.0591, 0.059, 0.059, 0.059, 0.0591, 0.0295)

# Cost constants (USD2025 after VINTAGE_MULT; legacy base shown in comments)
GCC_BASE = 100.0            # grid connection $/kWe  (legacy 100 x1.1 = 110)
VOM_BASE = 2.80             # variable O&M $/MWh      (legacy 2.80 x1.1 = 3.08)
FUEL_BASE = 10.30           # fuel $/MWh              (legacy 10.30 x1.1 = 11.33)

# Fixed-O&M site-average. Moderate and conservative site-average O&M levels.
FOM_COEFF_MOD = 181.0       # moderate coefficient
FOM_EXP_MOD = 0.72          # moderate exponent
FOM_COEFF_CON = 248.6       # conservative coefficient
FOM_EXP_CON = 0.695         # conservative exponent

# Tax credits
ITC_RATE_DEFAULT = 0.30
PTC_RATE_DEFAULT = 30.0     # $/MWh (only used if credit type == "PTC")

# Data-center / Mode-specific
COP_DEFAULT = 5.2
GRID_PRICE_DEFAULT = 35.0   # $/MWh (Mode 3 export credit)
DC_COST_OF_CAPITAL = 0.0    # Mode 4 (Mankala)
DC_OWNERSHIP_SHARE = 0.40   # Mode 4 share

# Technical defaults (1U / EPU)
UNIT_CAP_MWE = 1000.0       # pre-uprate per-unit capacity P
TOTAL_UNITS = 3             # N units at site
REFUEL_CYCLE_MO = 18.0
REFUEL_OUTAGE_MO = 1.0
UNPLANNED_OUTAGE = 0.02
PROJECT_LIFE_YR = 60
PPA_DURATION_YR = 30
DC_PEAK_MWE = 100.0         # data-center peak load (also the default uprate target)
HOURS_PER_YEAR = 8760.0

# Construction-duration discrete PMF for uprate (user brief): {2..6} weights.
UPRATE_DURATION_PMF = {2: 0.10, 3: 0.25, 4: 0.30, 5: 0.25, 6: 0.10}

# BESS (storage) parameters. Storage is applied when UprateInputs.bess_enabled is
# True; the dashboard turns it off unless BESS_ENABLED = "Yes" on the workbook's
# APEX_ACCERT_Interface sheet (default "No"). See src/apex/core/storage.py.
BESS_POWER_FRAC = 0.20
BESS_DURATION_HR = 4.0
BESS_ENERGY_COST_KWH = 391.0
BESS_POWER_COST_KW = 363.0
BESS_GRID_CONN_KW = 100.0
BESS_FOM_FRAC = 0.025
BESS_LIFE_YR = 15
BESS_ITC_RATE = 0.30


# --------------------------------------------------------------------------- #
#  Inputs
# --------------------------------------------------------------------------- #

@dataclass
class UprateInputs:
    """All knobs for one uprate pricing evaluation (1U / EPU).

    Every field defaults to the legacy-validated module constant, so an
    UprateInputs() built with no arguments reproduces the deterministic workbook
    exactly. The extra override fields (plant sizing, refuelling, financials, GCC,
    DC cost-of-capital) let the deterministic 'Uprate - PPA' sheet propagate its
    full input set into the UQ / sensitivity runs - unset => model default.
    """
    reactor_type: str = "PWR"          # "PWR" or "BWR"
    occ_source: str = "Default"        # "Default" or "INL2025"
    occ_per_kwe: float | None = None   # override $/kWe (else looked up by category)
    fom_mode: str = "moderate"         # "moderate" or "conservative" site-average O&M
    fom_per_mwh: float | None = None   # override Est. site O&M $/MWh (else Hanna eq.)
    vom_per_mwh: float | None = None   # override variable O&M $/MWh (else VOM_BASE*vintage); B130 / EXT_VOM
    fuel_per_mwh: float | None = None  # override fuel $/MWh (else FUEL_BASE*vintage)
    fuel_mult: float = 1.0             # fuel-cost-change multiplier (B29), applied to default fuel
    construction_years: int = 5        # cd
    cf_override: float | None = None   # override capacity factor (fraction); else derived
    ppa_duration_yr: int | None = None # override PPA term (yr); else PPA_DURATION_YR (30)
    wacc_real: float | None = None     # override real WACC (else derived from Rd/Re)
    residual_value_pct: float = 0.0    # RV % of TCI (Modes 2/3)
    credit_type: str = "ITC"           # "ITC" or "PTC"
    itc_rate: float = ITC_RATE_DEFAULT
    ptc_rate: float = PTC_RATE_DEFAULT
    dc_peak_mwe: float = DC_PEAK_MWE   # also the default total uprate target
    uprate_capacity_mwe: float | None = None   # total added MWe (default = dc_peak)
    grid_price: float = GRID_PRICE_DEFAULT
    dc_ownership_share: float = DC_OWNERSHIP_SHARE
    dc_cost_of_capital_real: float = DC_COST_OF_CAPITAL   # Mode-4 Mankala DC cost of capital (B184)
    cop: float = COP_DEFAULT
    bess_enabled: bool = False
    bess_cost_mult: float = 1.0        # storage-OCC sweep: scale power+energy $/unit
    # --- Propagated plant / financial overrides (default = module constant) ---
    unit_cap_mwe: float = UNIT_CAP_MWE          # pre-uprate per-unit capacity P (B4)
    total_units: int = TOTAL_UNITS              # N units at site (B5)
    refuel_cycle_mo: float = REFUEL_CYCLE_MO    # (B7)
    refuel_outage_mo: float = REFUEL_OUTAGE_MO  # (B8)
    unplanned_outage: float = UNPLANNED_OUTAGE  # (B9)
    project_life_yr: int = PROJECT_LIFE_YR      # (B12)
    debt_share: float = DEBT_SHARE              # (B46)
    rd_nominal: float = RD_NOMINAL              # (B48)
    re_nominal: float = RE_NOMINAL              # (B49)
    eq_constr_premium: float = EQ_CONSTR_PREMIUM  # (B50)
    tax_rate: float = TAX_RATE                  # (B51)
    inflation: float = INFLATION                # (B52)
    gcc_base: float = GCC_BASE                  # grid-connection base $/kWe (B85 / 1.1)


# --------------------------------------------------------------------------- #
#  Helpers
# --------------------------------------------------------------------------- #

def _crf(rate: float, n: int) -> float:
    """Capital recovery factor = -PMT(rate, n, 1)."""
    if rate == 0:
        return 1.0 / n
    return rate / (1.0 - (1.0 + rate) ** (-n))


def _npv(rate: float, cashflows) -> float:
    """Excel NPV: sum cf_t / (1+rate)^t for t=1..len (first cf is at t=1)."""
    return sum(cf / (1.0 + rate) ** (t + 1) for t, cf in enumerate(cashflows))


def _pvd(schedule, rate_nom_op: float) -> float:
    """PV of depreciation shield, discounted at nominal operational WACC."""
    return sum(d / (1.0 + rate_nom_op) ** (t + 1) for t, d in enumerate(schedule))


def _profin_factor(tax: float, pvd: float, itc: float) -> float:
    """NREL ITC basis-adjustment factor applied to capital recovery."""
    return (1.0 - tax * pvd * (1.0 - 0.5 * itc) - itc) / (1.0 - tax)


def _cff(construction_years: int, wacc_nom_con: float, tax: float) -> float:
    """Construction finance factor, even drawdown, mid-year convention."""
    cd = construction_years
    if cd <= 0:
        return 1.0
    total = 0.0
    for y in range(cd):
        ai = 1.0 + (1.0 - tax) * ((1.0 + wacc_nom_con) ** (cd - y - 0.5) - 1.0)
        total += (1.0 / cd) * ai
    return total


def _fom_est_site_per_mwh(reactor_type, n_units, n_uprated, P, dP,
                          coeff, exp):
    """Hanna (2024) capacity-weighted site-average O&M, $/MWh.

    EstSiteO&M = VINTAGE_MULT * coeff * (0.53/N + 0.47)
                 * [n_u*(P+dP)^exp + (N-n_u)*P^exp] / P_total_post

    VINTAGE ESCALATION: the base coefficient (``coeff`` = 181 moderate / 248.6
    conservative) is a USD2022 figure; the latest upstream deterministic model
    escalates it to USD2025 (``1.1*181*(...)`` in the strategy-table O&M row of
    ``src/apex/excel/legacy/uprate.py``). We mirror that here by multiplying by
    ``VINTAGE_MULT`` so the analysis-layer est. site O&M matches the current
    repository's deterministic Uprate cell. (Previously this was left
    un-escalated to match the older legacy cell; upstream changed that cell.)
    """
    f_N = (0.53 / n_units + 0.47)
    num = n_uprated * (P + dP) ** exp + (n_units - n_uprated) * P ** exp
    p_total_post = n_uprated * (P + dP) + (n_units - n_uprated) * P
    return VINTAGE_MULT * coeff * f_N * num / p_total_post


# --------------------------------------------------------------------------- #
#  Core pricing  (phased DCF for 1U / EPU)
# --------------------------------------------------------------------------- #

def price_uprate(inp: UprateInputs) -> dict:
    """Return the four PPA-mode phased prices ($/MWh) and key intermediates.

    Reproduces the legacy DCF_1U chain (Mode 1/2/3 = B9/B11/B13) plus the
    Mode-4 Mankala blend, including the BESS adder when ``bess_enabled``.
    """
    # ---- capacities (1U, EPU) ------------------------------------------- #
    P = inp.unit_cap_mwe
    N = inp.total_units
    n_u = 1
    total_uprate_mwe = inp.uprate_capacity_mwe or inp.dc_peak_mwe
    dP = total_uprate_mwe / n_u                       # per-unit uprate MWe
    # category is EPU by scope; OCC from table unless overridden
    if inp.occ_per_kwe is not None:
        occ = float(inp.occ_per_kwe)
    else:
        # Accept "INL2025"/"INL 2025" interchangeably; the engine key has a space.
        src = "INL 2025" if "INL" in inp.occ_source.upper() else "Default"
        occ = uprate_occ_per_kwe("EPU", reactor_type=inp.reactor_type,
                                 source=src)

    # ---- capacity factor ------------------------------------------------ #
    cf_calc = inp.refuel_cycle_mo / (inp.refuel_cycle_mo + inp.refuel_outage_mo)
    cf = cf_calc - inp.unplanned_outage
    if inp.cf_override is not None:
        cf = float(inp.cf_override)
    annual_gen = total_uprate_mwe * HOURS_PER_YEAR * cf

    # ---- data-center shares (cubic polys in COP) ------------------------ #
    cop = inp.cop
    it_load_share = (0.0004 * cop ** 3 - 0.0099 * cop ** 2
                     + 0.086 * cop + 0.4269)
    dc_load_factor = (-0.0008 * cop ** 3 + 0.018 * cop ** 2
                      - 0.1459 * cop + 1.3197)

    # ---- financial rates ------------------------------------------------ #
    we = 1.0 - inp.debt_share
    wacc_nom_op = (inp.debt_share * inp.rd_nominal * (1 - inp.tax_rate)
                   + we * inp.re_nominal)
    wacc_nom_con = (inp.debt_share * inp.rd_nominal * (1 - inp.tax_rate)
                    + we * (inp.re_nominal + inp.eq_constr_premium))
    if inp.wacc_real is not None:
        wacc_real = float(inp.wacc_real)
    else:
        wacc_real = (1.0 + wacc_nom_op) / (1.0 + inp.inflation) - 1.0

    # ---- ITC / MACRS / ProFinFactor ------------------------------------- #
    itc_eff = inp.itc_rate if inp.credit_type == "ITC" else 0.0
    # ITC forces 48E -> 5yr MACRS; else default here is 5yr too (new nuclear).
    schedule = MACRS_5YR
    pvd = _pvd(schedule, wacc_nom_op)
    profin = _profin_factor(inp.tax_rate, pvd, itc_eff)

    # PTC (only if credit type == PTC)
    ppa_yr = int(inp.ppa_duration_yr) if inp.ppa_duration_yr is not None else PPA_DURATION_YR
    crf_life = _crf(wacc_real, inp.project_life_yr)
    crf_ppa = _crf(wacc_real, ppa_yr)
    crf_10 = _crf(wacc_real, 10)
    if inp.credit_type == "PTC":
        ptc_raw = inp.ptc_rate
    else:
        ptc_raw = 0.0

    # ---- capital (CFF, TCI, CapEx) -------------------------------------- #
    cd = int(inp.construction_years)
    cff = _cff(cd, wacc_nom_con, inp.tax_rate)
    gcc = inp.gcc_base * VINTAGE_MULT
    tci_per_kwe = (occ + gcc) * cff
    capex_mil = tci_per_kwe * total_uprate_mwe * 1000.0 / 1e6  # $M

    # ---- O&M / fuel ----------------------------------------------------- #
    if inp.fom_per_mwh is not None:
        est_site_om = float(inp.fom_per_mwh)
    else:
        coeff, exp = ((FOM_COEFF_MOD, FOM_EXP_MOD) if inp.fom_mode == "moderate"
                      else (FOM_COEFF_CON, FOM_EXP_CON))
        est_site_om = _fom_est_site_per_mwh(inp.reactor_type, N, n_u, P, dP,
                                            coeff, exp)
    vom = (float(inp.vom_per_mwh) if inp.vom_per_mwh is not None
           else VOM_BASE * VINTAGE_MULT)
    fuel = (inp.fuel_per_mwh if inp.fuel_per_mwh is not None
            else FUEL_BASE * VINTAGE_MULT * inp.fuel_mult)
    total_vom_fuel = vom + fuel
    # Fixed O&M $/kWe-yr = (site O&M - VOM) * 8.760 * CF, matching the latest
    # upstream deterministic Uprate: the strategy-table O&M (now vintage-escalated
    # in ``est_site_om``) and the escalated VOM share a single formula, so the
    # old "strategy-table (un-escalated)" vs "main-calc (escalated)" split is gone
    # -- both the phased DCF (Modes 1/2/3) and the Mode-4 Mankala base use the
    # same escalated Fixed O&M now.
    fom_per_kwe_yr = (est_site_om - vom) * 8.760 * cf
    annual_fom_mil = fom_per_kwe_yr * total_uprate_mwe * 1000.0 / 1e6  # $M (DCF)
    annual_fom_mil_main = annual_fom_mil

    # ---- phased DCF: build per-year cashflows --------------------------- #
    # Single unit starts at project year 1; construction years 1..cd;
    # operations start at year 1+cd. Horizon long enough for life + cd + ppa.
    horizon = cd + inp.project_life_yr + 2
    years = range(1, horizon + 1)
    start = 1                                   # unit start year
    per_unit_capex_base = occ + gcc             # $/kWe before CFF
    mw_scale = (dP) * 1000.0 * profin           # per-unit MW * 1000 * ProFin

    occ_cf, cfc_cf, ptc_cf, fom_life_cf, vomfuel_cf, gen_life_cf = ([] for _ in range(6))
    ppa_gen_cf, ppa_fom_cf, export_cf, dc_cons_cf, rv_cf = ([] for _ in range(5))

    draw = [1.0 / cd] * cd                       # even drawdown fractions
    contracted_mw = total_uprate_mwe
    for yr in years:
        # construction window for this unit: start <= yr < start+cd
        in_constr = (start <= yr < start + cd)
        if cd > 0 and in_constr:
            k = yr - start                       # 0-based build year index
            frac = draw[k] if k < cd else 0.0
            capex_full = per_unit_capex_base * frac * mw_scale
        elif cd == 0 and yr == start:
            capex_full = per_unit_capex_base * mw_scale
        else:
            capex_full = 0.0
        occ_cf.append(-capex_full / cff if cff else 0.0)
        cfc_cf.append(-capex_full * (1.0 - 1.0 / cff) if cff else 0.0)

        # operations: yr >= start+cd
        op = (yr >= start + cd)
        in_life = op and (yr < start + cd + inp.project_life_yr)
        in_ptc = op and (yr < start + cd + 10)
        in_ppa = op and (yr < start + cd + ppa_yr)

        gen = annual_gen if in_life else 0.0
        gen_life_cf.append(gen)
        ptc_cf.append((annual_gen if in_ptc else 0.0)
                      * (ptc_raw / (1.0 - inp.tax_rate)))
        fom_life_cf.append(-(annual_fom_mil * 1e6 if in_life else 0.0))
        vomfuel_cf.append(-gen * total_vom_fuel)

        # PPA-term rows (Mode 2/3)
        ppa_gen = annual_gen if in_ppa else 0.0
        ppa_gen_cf.append(ppa_gen)
        ppa_fom_cf.append(-(annual_fom_mil * 1e6 if in_ppa else 0.0))
        # DC consumption (capped at dc_peak), export = total gen - dc consumption
        if in_ppa:
            dc_cons = min(total_uprate_mwe, inp.dc_peak_mwe) * dc_load_factor * HOURS_PER_YEAR
        else:
            dc_cons = 0.0
        dc_cons_cf.append(dc_cons)
        export_cf.append((ppa_gen - dc_cons) * inp.grid_price)
        # residual value: single credit at year start+cd+ppa
        if yr == start + cd + ppa_yr:
            rv = (per_unit_capex_base * cff * mw_scale) * inp.residual_value_pct
        else:
            rv = 0.0
        rv_cf.append(rv)

    r = wacc_real
    npv_occ = _npv(r, occ_cf)
    npv_cfc = _npv(r, cfc_cf)
    npv_ptc = _npv(r, ptc_cf)
    npv_fom_life = _npv(r, fom_life_cf)
    npv_vomfuel = _npv(r, vomfuel_cf)
    npv_gen_life = _npv(r, gen_life_cf)
    npv_ppa_gen = _npv(r, ppa_gen_cf)
    npv_ppa_fom = _npv(r, ppa_fom_cf)
    npv_export = _npv(r, export_cf)
    npv_dc_cons = _npv(r, dc_cons_cf)
    npv_rv = _npv(r, rv_cf)

    # The legacy (1+r) shift on the capex rows (year-0 start convention)
    cap_npv = (npv_occ + npv_cfc) * (1.0 + r)
    total_npv_costs = cap_npv + npv_fom_life + npv_vomfuel

    # ---- mode prices (no BESS yet) -------------------------------------- #
    mode1 = -(total_npv_costs + npv_ptc) / npv_gen_life
    mode2 = ((-cap_npv - npv_rv - npv_ppa_fom - npv_ptc) / npv_ppa_gen
             + total_vom_fuel)
    # Mode 3 FULL UNDERWRITE (latest upstream: core/dcf.py phased_modes, B13):
    #   P = (F + VOM*E_N - R_settle - PTC*E_N) / E_DC
    # VOM/fuel billed on PPA-term NUCLEAR generation (npv_ppa_gen = E_N), the full
    # plant PTC credited, signed settlement (npv_export = R_settle) applied; the
    # OLD trailing per-DC-MWh "+ total_vom_fuel" adder is REMOVED. Surplus is thus
    # credited at the merchant margin (p_grid - VOM) implicitly.
    mode3 = ((-cap_npv - npv_rv - npv_ppa_fom
              + total_vom_fuel * npv_ppa_gen - npv_ptc - npv_export)
             / npv_dc_cons)

    # ---- BESS adder ----------------------------------------------------- #
    bess = _bess_adders(inp, total_uprate_mwe, annual_gen, cf,
                        wacc_nom_op, wacc_nom_con, wacc_real, dc_load_factor,
                        crf_life)
    m1 = mode1 + bess["m1"]
    m2 = mode2 + bess["m2"]
    m3 = mode3 + bess["m3"]

    # ---- Mode 4 (Mankala) ---------------------------------------------- #
    share = inp.dc_ownership_share
    blended_wacc = share * inp.dc_cost_of_capital_real + (1 - share) * wacc_real
    crf_m4 = _crf(blended_wacc, inp.project_life_yr)
    # Base price uses all-at-once CapEx (CFF-grossed) with ProFin, life horizon
    base_price = ((capex_mil * crf_m4 * profin + annual_fom_mil_main) / annual_gen * 1e6
                  + total_vom_fuel
                  - (ptc_raw / (1 - inp.tax_rate)) * (crf_life / crf_10))
    market_price = m1                       # Mode-1 phased (with BESS)
    m4 = share * base_price + (1 - share) * market_price + share * bess["m4"]

    return {
        "mode1": m1, "mode2": m2, "mode3": m3, "mode4": m4,
        "mode1_nobess": mode1, "mode2_nobess": mode2, "mode3_nobess": mode3,
        # intermediates (for validation / display)
        "occ_per_kwe": occ, "cf": cf, "annual_gen": annual_gen,
        "wacc_real": wacc_real, "wacc_nom_op": wacc_nom_op,
        "wacc_nom_con": wacc_nom_con, "pvd": pvd, "profin": profin,
        "cff": cff, "tci_per_kwe": tci_per_kwe, "capex_mil": capex_mil,
        "est_site_om": est_site_om, "fom_per_kwe_yr": fom_per_kwe_yr,
        "annual_fom_mil": annual_fom_mil, "total_vom_fuel": total_vom_fuel,
        "vom_per_mwh": vom, "fuel_per_mwh": fuel,
        "construction_years": cd,
        "it_load_share": it_load_share, "dc_load_factor": dc_load_factor,
        "bess": bess,
    }


def _bess_adders(inp, total_uprate_mwe, annual_gen, cf,
                 wacc_nom_op, wacc_nom_con, wacc_real, dc_load_factor,
                 crf_life):
    """Per-mode BESS $/MWh adders (0 when disabled)."""
    if not inp.bess_enabled:
        return {"m1": 0.0, "m2": 0.0, "m3": 0.0, "m4": 0.0}
    mult = inp.bess_cost_mult
    power_mw = BESS_POWER_FRAC * total_uprate_mwe
    overnight = (1000.0 * power_mw
                 * (BESS_POWER_COST_KW * mult
                    + BESS_DURATION_HR * BESS_ENERGY_COST_KWH * mult)
                 * VINTAGE_MULT)
    grid_conn = 1000.0 * power_mw * BESS_GRID_CONN_KW * VINTAGE_MULT
    bess_cff = 1.0 + (1.0 - inp.tax_rate) * ((1.0 + wacc_nom_con) ** 0.5 - 1.0)
    installed = (overnight + grid_conn) * bess_cff
    bess_crf = _crf(wacc_real, BESS_LIFE_YR)
    pvd5 = _pvd(MACRS_5YR, wacc_nom_op)
    bess_profin = _profin_factor(inp.tax_rate, pvd5, BESS_ITC_RATE)
    annual_fom = overnight * BESS_FOM_FRAC
    numerator = installed * bess_crf * bess_profin + annual_fom

    contracted_mwh = total_uprate_mwe * HOURS_PER_YEAR * cf
    dc_consumption = min(total_uprate_mwe, inp.dc_peak_mwe) * dc_load_factor * HOURS_PER_YEAR
    m1 = numerator / annual_gen
    m2 = numerator / contracted_mwh
    m3 = numerator / dc_consumption if dc_consumption else 0.0

    # Mode 4 blended base BESS adder
    share = inp.dc_ownership_share
    blended_real = share * inp.dc_cost_of_capital_real + (1 - share) * wacc_real
    # Blended NOMINAL rate for the depreciation PV = (1 + blended real)(1 + i) - 1,
    # as in the workbook, core/storage.py and the manual (Section "Battery Storage").
    blended_nom = (1 + blended_real) * (1 + inp.inflation) - 1
    pvd_m4 = _pvd(MACRS_5YR, blended_nom)
    profin_m4 = _profin_factor(inp.tax_rate, pvd_m4, BESS_ITC_RATE)
    crf_m4 = _crf(blended_real, BESS_LIFE_YR)
    num_m4 = installed * crf_m4 * profin_m4 + annual_fom
    m4 = num_m4 / annual_gen

    return {"m1": m1, "m2": m2, "m3": m3, "m4": m4}


if __name__ == "__main__":
    # Quick self-check against the legacy deterministic workbook defaults.
    res = price_uprate(UprateInputs(reactor_type="PWR", occ_source="Default"))
    print("=== Uprate 1U/EPU PWR, Default OCC, defaults ===")
    for k in ("occ_per_kwe", "cf", "wacc_real", "pvd", "profin", "cff",
              "tci_per_kwe", "capex_mil", "est_site_om", "annual_fom_mil",
              "total_vom_fuel"):
        print(f"  {k:16s} = {res[k]:.4f}")
    print("  --- BESS adders:", {k: round(v, 3) for k, v in res["bess"].items()})
    print("  --- no-BESS: M1=%.2f M2=%.2f M3=%.2f"
          % (res["mode1_nobess"], res["mode2_nobess"], res["mode3_nobess"]))
    print("  --- with BESS: M1=%.2f M2=%.2f M3=%.2f M4=%.2f"
          % (res["mode1"], res["mode2"], res["mode3"], res["mode4"]))

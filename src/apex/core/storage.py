"""Optional BESS (battery energy storage) price adder for the four pricing modes.

This is an ADD-ON to APEX, disabled by default. When ScenarioInput.storage is
enabled, APEX adds a per-mode storage adder ($/MWh) to each pricing mode (both
standard and phased forms). With storage disabled, every adder is 0.0 and APEX's
numbers are unchanged.

Design notes
------------
* NPP/plant quantities (installed capacity, capacity factor, generation,
  contracted and data-center energy, WACC, horizons, ownership share) are taken
  FROM the resolved APEX scenario - they are NOT re-declared here. Only genuinely
  new, storage-specific inputs live on StorageInputs.
* Storage is deployed all at once at the start of the project, so the SAME adder
  applies to a mode's standard and phased price (no phasing distinction for a
  battery). The caller adds the returned adder to both forms.
* Storage tax credit is ITC only - there is no PTC path for a battery.
* Cost vintage: the $/kWh and $/kW figures are USD2022; they are escalated x1.10
  when the scenario dollar_year is "USD2025" (APEX's documented 1.1x rule).

The math, per mode:

* Overnight CapEx = 1000 x power_mw x (power $/kW + duration x energy $/kWh)
  x vintage; grid connection = 1000 x power_mw x grid $/kW x vintage; annual
  fixed O&M = fom_fraction x overnight CapEx.
* Installed CapEx = (overnight + grid connection) x CFF, with the plant's
  construction-finance accumulation applied to the battery's own build schedule.
* ProFinFactor with the storage ITC and 5-year MACRS (PVD at the nominal
  operational rate).
* The battery is replaced every battery_life_years over the mode's horizon. A
  battery with life left at the end of the horizon is credited a residual
  value equal to its capital-recovery (annuity) value for the unused years.
* Adder = (ProFinFactor x PV of net capital + PV of fixed O&M) / PV of energy.
  This equals the closed form (CapEx x CRF(life) x ProFinFactor + FOM) / energy
  used by the formula workbooks, for any horizon.

Equations: APEX Technical Documentation, Section "Battery Storage (BESS) Price
Adder" (and Eqs. for PVD, CFF, ProFinFactor and CRF).
"""

from __future__ import annotations

# 5-year MACRS schedule (same as APEX manual eq. 4). Storage ITC -> 5-yr MACRS.
_MACRS_5YR = (0.20, 0.32, 0.192, 0.1152, 0.1152, 0.0576)


def _pvd_5yr(nominal_rate: float) -> float:
    """Present value of 5-year MACRS depreciation at the operational nominal WACC."""
    return sum(f / (1 + nominal_rate) ** year
               for year, f in enumerate(_MACRS_5YR, start=1))


def _profin_factor(tax_rate: float, pvd: float, itc_rate: float) -> float:
    """NREL ProFinFactor with ITC (half-ITC depreciation basis reduction)."""
    return (1 - tax_rate * pvd * (1 - itc_rate / 2) - itc_rate) / (1 - tax_rate)


def _cff(st, wacc_nom_con: float, tax_rate: float) -> float:
    """Construction finance factor for the battery (APEX CFF accumulation).

    The construction schedule is validated by StorageInputs."""
    C = st.construction_years
    f = tuple(st.construction_spend_fractions)
    cff = 0.0
    for y, fraction in enumerate(f):
        accumulation_years = C - y - 0.5
        ai_y = 1 + (1 - tax_rate) * ((1 + wacc_nom_con) ** accumulation_years - 1)
        cff += fraction * ai_y
    return cff


def _pv_annuity(amount: float, rate: float, years: int) -> float:
    """Present value of a level annual amount over `years` at real `rate`."""
    return sum(amount / (1 + rate) ** t for t in range(1, years + 1))


def _crf(rate: float, years: int) -> float:
    """Capital recovery factor = rate / (1 - (1 + rate)^-years)."""
    if rate == 0:
        return 1.0 / years
    return rate / (1 - (1 + rate) ** -years)


def storage_costs(st, power_mw: float, vintage_mult: float,
                  wacc_nom_con: float, tax_rate: float) -> dict:
    """Overnight CapEx, installed CapEx (with construction finance), and annual FOM
    for a battery of `power_mw` and st.bess_duration_hr, in dollars."""
    overnight_per_kw = (st.power_cost_per_kw
                        + st.bess_duration_hr * st.energy_cost_per_kwh) * vintage_mult
    overnight = 1000.0 * power_mw * overnight_per_kw
    annual_fom = overnight * st.fom_fraction_of_overnight_capex   # vintage already in overnight
    grid_connection = 1000.0 * power_mw * st.grid_connection_cost_per_kwe * vintage_mult
    cff = _cff(st, wacc_nom_con, tax_rate)
    construction_finance_cost = (overnight + grid_connection) * (cff - 1)
    capex = overnight + grid_connection + construction_finance_cost
    return {"overnight": overnight, "annual_fom": annual_fom, "cff": cff,
            "construction_finance_cost": construction_finance_cost, "capex": capex,
            "energy_mwh": power_mw * st.bess_duration_hr}


def _vintage_adder(st, horizon: int, real_rate: float, nominal_rate: float,
                   annual_mwh: float, capex: float, annual_fom: float,
                   tax_rate: float) -> float:
    """Levelized storage adder ($/MWh) for one mode.

    The battery is installed at t = 0, L, 2L, ... (L = battery_life_years) while
    t < horizon. When the horizon is not a whole number of battery lives, the
    last battery still has life left at the horizon; it is credited a residual
    value equal to the present value, at the horizon, of its remaining
    capital-recovery payments capex x CRF(real_rate, L). The result therefore
    equals the closed form (capex x CRF(L) x ProFinFactor + FOM) / energy that
    the formula workbooks use, for any horizon."""
    if annual_mwh <= 0:
        raise ValueError("storage: annual energy denominator must be positive")
    if horizon <= 0:
        raise ValueError(f"storage: horizon must be positive; got {horizon}")
    life = st.battery_life_years
    pvd = _pvd_5yr(nominal_rate)
    pf = _profin_factor(tax_rate, pvd, st.bess_itc_rate)
    install_years = range(0, horizon, life)
    tci_all = sum(capex / (1 + real_rate) ** t for t in install_years)
    unused_years = install_years[-1] + life - horizon   # 0 if horizon is a multiple of life
    residual_at_horizon = capex * _crf(real_rate, life) * sum(
        1 / (1 + real_rate) ** t for t in range(1, unused_years + 1))
    tci_all -= residual_at_horizon / (1 + real_rate) ** horizon
    tci_all_adjusted = tci_all * pf
    pv_fom = _pv_annuity(annual_fom, real_rate, horizon)
    pv_energy = _pv_annuity(annual_mwh, real_rate, horizon)
    net_pv = tci_all_adjusted + pv_fom
    return net_pv / pv_energy


def storage_adders(st, *, total_cap_mwe: float, cf: float, gen_mwh: float,
                   contracted_mwh: float, dc_consumption_mwh: float,
                   wacc_real: float, wacc_nom_op: float, wacc_nom_con: float,
                   inflation: float, tax_rate: float,
                   project_life_yr: int, ppa_duration_yr: int,
                   dc_ownership_share: float, dc_coc_real: float,
                   dollar_year: str) -> dict:
    """Per-mode BESS adders ($/MWh) to add to Modes 1-4 (std and phased alike).

    Returns {"mode1","mode2","mode3","mode4","power_mw","capex","annual_fom"}.
    All NPP quantities are passed in from the resolved APEX scenario.
    """
    if not st.enabled or st.bess_power_frac_of_peak <= 0:
        return {"mode1": 0.0, "mode2": 0.0, "mode3": 0.0, "mode4": 0.0,
                "power_mw": 0.0, "capex": 0.0, "annual_fom": 0.0}

    vintage_mult = 1.10 if dollar_year == "USD2025" else 1.0
    # User sizes the battery as a fraction of total installed NPP capacity.
    power_mw = st.bess_power_frac_of_peak * total_cap_mwe
    costs = storage_costs(st, power_mw, vintage_mult, wacc_nom_con, tax_rate)
    capex, annual_fom = costs["capex"], costs["annual_fom"]

    # Mode 1 (whole-plant LCOE, project life) and Mode 2/3 (PPA term).
    a1 = _vintage_adder(st, project_life_yr, wacc_real, wacc_nom_op,
                        gen_mwh, capex, annual_fom, tax_rate)
    a2 = _vintage_adder(st, ppa_duration_yr, wacc_real, wacc_nom_op,
                        contracted_mwh, capex, annual_fom, tax_rate)
    a3 = _vintage_adder(st, ppa_duration_yr, wacc_real, wacc_nom_op,
                        dc_consumption_mwh, capex, annual_fom, tax_rate)

    # Mode 4 (Mankala): ownership-blended discount rate, blended at the price level.
    s = dc_ownership_share
    blended_real = s * dc_coc_real + (1 - s) * wacc_real
    blended_nom = (1 + blended_real) * (1 + inflation) - 1
    base4 = _vintage_adder(st, project_life_yr, blended_real, blended_nom,
                           gen_mwh, capex, annual_fom, tax_rate)
    a4 = s * base4 + (1 - s) * a1

    return {"mode1": a1, "mode2": a2, "mode3": a3, "mode4": a4,
            "power_mw": power_mw, "capex": capex, "annual_fom": annual_fom}

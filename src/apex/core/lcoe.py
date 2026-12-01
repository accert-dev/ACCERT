"""The four standard pricing modes, numeric.
All monetary flows in million USD unless noted; prices in $/MWh.

Reference: APEX Technical Documentation,
§6 Pricing Mode Formulations: §6.1 Mode 1 LCOE, §6.2 Mode 2 Two-Part PPA,
§6.3 Mode 3 Shared-Risk PPA, §6.4 Mode 4 Mankala.

Reference values are regression-locked in test/integration/*_parity.py. Those
tests check parity with the legacy APEX workbook and previously recorded
results; they are not an independent validation of the ATB equations.
"""

from __future__ import annotations


def mode1_lcoe_std(capex_all_million: float, fcr_life: float, fom_million: float,
                   gen_mwh: float, total_vom: float, ptc_eff_60: float) -> float:
    """Standard LCOE ($/MWh), 60-yr GROSS basis. RV does not apply."""
    annual_cap = capex_all_million * fcr_life            # million $/yr
    total_fixed = annual_cap + fom_million               # million $/yr
    return total_fixed * 1e6 / gen_mwh + total_vom - ptc_eff_60


def mode2_two_part_std(capex_net_million: float, fcr_ppa: float, fom_million: float,
                       contracted_mw: float, cf: float,
                       total_vom: float, ptc_eff_ppa: float) -> float:
    """Two-Part PPA ($/MWh). Uses NET CapEx (gross - PV0[RV]) over the PPA term.

    Allocation (current hybrid, documented in the manual as an open policy item):
    whole-plant fixed cost over contracted MWh; VOM and PTC per contracted MWh;
    uncontracted output and its merchant revenue are not credited to the buyer."""
    cap_rec = capex_net_million * fcr_ppa                 # million $/yr
    total_req = cap_rec + fom_million                     # million $/yr
    fixed = total_req * 1e6 / (contracted_mw * 8760 * cf)
    return fixed + total_vom - ptc_eff_ppa


def mode3_shared_risk_std(fixed_requirement_million: float,
                          nuclear_generation_mwh: float,
                          dc_consumption_mwh: float,
                          settlement_volume_mwh: float,
                          grid_price_per_mwh: float,
                          total_vom_per_mwh: float,
                          ptc_eff_ppa_per_mwh: float) -> float:
    """Shared-Risk PPA ($/MWh), full-underwrite basis.

    P = (F + (v - q) * E_N - R_settle) / E_DC

    The buyer carries the whole-plant fixed requirement F (Mode-2 NET CapEx +
    FOM). VOM/fuel (v) are incurred on nuclear generation E_N, and the full plant
    PTC benefit (q * E_N) offsets the obligation. The signed settlement
    R_settle = (E_N - E_DC) * p_grid is positive for exports (surplus credited at
    the margin p_grid - v) and negative for grid-backed shortfalls."""
    settlement_dollars = settlement_volume_mwh * grid_price_per_mwh
    plant_variable_cost_dollars = total_vom_per_mwh * nuclear_generation_mwh
    ptc_benefit_dollars = ptc_eff_ppa_per_mwh * nuclear_generation_mwh
    buyer_requirement_dollars = (
        fixed_requirement_million * 1e6
        + plant_variable_cost_dollars
        - settlement_dollars
        - ptc_benefit_dollars
    )
    return buyer_requirement_dollars / dc_consumption_mwh


def mode4_mankala_base(capex_all_million: float, blended_crf: float, profin: float,
                       fom_million: float, gen_mwh: float,
                       total_vom: float, ptc_eff_60: float) -> float:
    """Mankala base (at-cost) price ($/MWh). GROSS, 60-yr; RV does not apply."""
    annual = capex_all_million * blended_crf * profin + fom_million
    return annual * 1e6 / gen_mwh + total_vom - ptc_eff_60


def mode4_mankala_std(mankala_base: float, market_price: float, dc_share: float) -> float:
    """Mankala average PPA ($/MWh) = DC share at cost + utility share at market LCOE."""
    return dc_share * mankala_base + (1 - dc_share) * market_price

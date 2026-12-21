"""Assemble scenario components into the shared pricing calculation.

Greenfield, C2N, and other supported scenarios provide their component costs
to this module, which evaluates the common financing, tax, capital, residual
value, and pricing equations.
"""

from __future__ import annotations

from apex.io.inputs import ScenarioInput
from apex.io.results import ModeResults
from apex.core import (
    finance,
    macrs,
    om,
    tax_credits,
    occ as occ_mod,
    plant,
    residual,
    datacenter,
    lcoe,
)
from apex.core import dcf as dcf_mod

# Correct IRA treatment: ITC -> §48E -> 5-yr MACRS (APEX manual §2.7).
FORCE_48E_ON_ITC = True


def evaluate_from_components(
    inp: ScenarioInput,
    *,
    occ_1st: float,
    gcc: float,
    est_total_om_mwh: float,
    vom_mwh: float,
    fuel_mwh: float,
) -> tuple[ModeResults, dict[str, float]]:
    """Return (ModeResults, extras) from scenario-specific component costs."""
    tech, fin, tax = inp.technical, inp.financial, inp.tax

    cf = plant.capacity_factor(tech)
    total_cap = plant.total_capacity_mwe(tech)
    gen = plant.annual_generation_mwh(tech)

    wacc_op_nom, wacc_con_nom, wacc_real = finance.wacc(fin)
    crf_life = finance.crf(wacc_real, tech.project_life_yr)
    crf_ppa = finance.crf(wacc_real, tech.ppa_duration_yr)
    crf_10 = finance.crf(wacc_real, 10)

    itc_eff = tax_credits.effective_itc_rate(tax)
    schedule = tax_credits.resolved_schedule(tax, force_48e_on_itc=FORCE_48E_ON_ITC)
    pvd_eff = macrs.pvd(schedule, wacc_op_nom)
    profin = tax_credits.profin_factor(fin.tax_rate, pvd_eff, itc_eff)
    fcr_life = finance.fcr(crf_life, profin)
    fcr_ppa = finance.fcr(crf_ppa, profin)
    raw_ptc = tax_credits.raw_ptc(tax)
    ptc_eff_60 = tax_credits.effective_levelized_ptc(raw_ptc, fin.tax_rate, crf_life, crf_10)
    ptc_eff_ppa = tax_credits.effective_levelized_ptc(raw_ptc, fin.tax_rate, crf_ppa, crf_10)

    m_all = occ_mod.m_all_factor(
        tech.n_units,
        inp.apply_multi_unit_saving,
    )

    cff = occ_mod.cff(
        inp.construction_duration_years,
        wacc_con_nom,
        fin.tax_rate,
    )

    tci_all_kwe = occ_mod.tci_all_at_once_per_kwe(
        occ_1st,
        m_all,
        gcc,
        cff,
    )
    capex_all_million = tci_all_kwe * total_cap / 1000.0

    fom_kwe = om.resolve_fixed_om_per_kwe_yr(
        inp,
        cf,
        est_total_om_mwh=est_total_om_mwh,
        vom_mwh=vom_mwh,
    )
    fom_million = fom_kwe * total_cap / 1000.0
    total_vom = vom_mwh + fuel_mwh

    rv_pct = inp.resolved_residual_value_pct()
    rv_tau = residual.rv_at_tau_per_kwe(tci_all_kwe, rv_pct)
    pv0_rv = residual.pv0_rv_million(rv_tau, total_cap, wacc_real, tech.ppa_duration_yr)
    capex_net_million = residual.tci_net_million(capex_all_million, pv0_rv)

    contracted_total_mwe = inp.resolved_contracted_total_mwe()
    dc_peak_mwe = inp.resolved_dc_peak_load_mwe()

    m1 = lcoe.mode1_lcoe_std(capex_all_million, fcr_life, fom_million, gen, total_vom, ptc_eff_60)
    m2 = lcoe.mode2_two_part_std(capex_net_million, fcr_ppa, fom_million,
                                 contracted_total_mwe, cf, total_vom, ptc_eff_ppa)
    dc_lf = datacenter.dc_load_factor(inp.cop)
    dc_consumption = dc_peak_mwe * 8760 * dc_lf
    export_vol = gen - dc_consumption
    m2_total_req_million = capex_net_million * fcr_ppa + fom_million
    m3 = lcoe.mode3_shared_risk_std(m2_total_req_million, gen, dc_consumption, export_vol,
                                    inp.grid_price_per_mwh, total_vom, ptc_eff_ppa)
    blended_wacc = (
        inp.dc_ownership_share * inp.dc_cost_of_capital_real
        + (1 - inp.dc_ownership_share) * wacc_real
    )
    blended_crf = finance.crf(blended_wacc, tech.project_life_yr)
    mankala_base = lcoe.mode4_mankala_base(capex_all_million, blended_crf, profin,
                                           fom_million, gen, total_vom, ptc_eff_60)
    m4 = lcoe.mode4_mankala_std(mankala_base, m1, inp.dc_ownership_share)

    # --- Phased modes: 100-column DCF levelization (60-year operating life per unit) ---
    di = dcf_mod.DcfInputs(
        n_units=tech.n_units, phasing=inp.phasing_strategy,
        interval_months=inp.phasing_interval_months,
        construction_years=inp.construction_duration_years,
        life_years=tech.project_life_yr, ppa_duration_years=tech.ppa_duration_yr,
        occ_1st=occ_1st, gcc=gcc, cff=cff, profin=profin, wacc_real=wacc_real,
        unit_cap_mwe=tech.unit_capacity_mwe, total_cap_mwe=total_cap,
        annual_gen_total_mwh=gen, annual_fom_dollars=fom_kwe * total_cap * 1000,
        total_vom_per_mwh=total_vom, rv_pct=rv_pct,
        m2_contracted_mw=contracted_total_mwe, dc_load_mwe=dc_peak_mwe,
        dc_lf=dc_lf, grid_price_per_mwh=inp.grid_price_per_mwh,
        raw_ptc_per_mwh=raw_ptc, tax_rate=fin.tax_rate,
        learning_rate=occ_mod.learning_rate(tech.unit_capacity_mwe),
        apply_multi_unit_saving=inp.apply_multi_unit_saving,
        ext_occ_enabled=inp.overrides.occ[0], ext_occ_value=inp.overrides.occ[1],
        drawdown_weights=occ_mod.cff_weights(inp.construction_duration_years),
    )
    occ_units = dcf_mod.unit_occ_vector(di)
    effective_avg_occ = sum(occ_units) / len(occ_units)
    p1, p2, p3, p4 = dcf_mod.phased_modes(di, mankala_base, inp.dc_ownership_share)

    # --- Optional BESS storage adder (off by default; same adder on std & phased) ---
    from apex.core import storage as storage_mod
    adders = storage_mod.storage_adders(
        inp.storage,
        total_cap_mwe=total_cap, cf=cf, gen_mwh=gen,
        contracted_mwh=contracted_total_mwe * 8760 * cf,
        dc_consumption_mwh=dc_consumption,
        wacc_real=wacc_real, wacc_nom_op=wacc_op_nom, wacc_nom_con=wacc_con_nom,
        inflation=fin.inflation, tax_rate=fin.tax_rate,
        project_life_yr=tech.project_life_yr, ppa_duration_yr=tech.ppa_duration_yr,
        dc_ownership_share=inp.dc_ownership_share,
        dc_coc_real=inp.dc_cost_of_capital_real, dollar_year=inp.dollar_year,
    )
    a1, a2, a3, a4 = adders["mode1"], adders["mode2"], adders["mode3"], adders["mode4"]

    modes = ModeResults(
        mode1_lcoe_std=m1 + a1, mode1_lcoe_phased=p1 + a1,
        mode2_ppa_std=m2 + a2, mode2_ppa_phased=p2 + a2,
        mode3_ppa_std=m3 + a3, mode3_ppa_phased=p3 + a3,
        mode4_ppa_std=m4 + a4, mode4_ppa_phased=p4 + a4,
    )
    extras = {
        "storage_adders": adders,
        "occ_1st_unit_per_kwe": occ_1st,
        "tci_all_at_once_per_kwe": tci_all_kwe,
        "capacity_factor": cf,
        "total_cap_mwe": total_cap,
        "gcc_per_kwe": gcc,
        "mankala_base": mankala_base,
        "effective_avg_occ_per_kwe": effective_avg_occ,
    }
    return modes, extras

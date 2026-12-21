"""Numeric economics for uprating existing nuclear reactors.

Uprate pricing applies only to incremental added capacity. The host plant's
existing capital is excluded. Supported strategies distribute the requested
data-center load across one, two, three, or all site units.

Reference: APEX Technical Documentation, Section 10.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from apex.core import (
    datacenter,
    dcf as dcf_mod,
    finance,
    lcoe,
    macrs,
    occ as occ_mod,
    plant,
    residual,
    storage as storage_mod,
    tax_credits,
)
from apex.core.constants import (
    FOM_MULTI_A,
    FOM_MULTI_B,
    USD2025_MULTIPLIER,
)
from apex.io.inputs import (
    ScenarioInput,
    UprateInputs,
    normalize_uprate_strategy,
)
from apex.io.results import ModeResults, ScenarioResult


UprateCategory = Literal["MUR", "SPU", "EPU", "EPU+"]
ReactorType = Literal["PWR", "BWR"]
OccSource = Literal["Default", "INL 2025"]


# INL/RPT-25-89185 Table 2, USD2025 $/kWe of added capacity.
_INL_2025: dict[str, dict[str, float]] = {
    "MUR": {"PWR": 1412.0, "BWR": 1412.0},
    "SPU": {"PWR": 7938.0, "BWR": 3000.0},
    "EPU": {"PWR": 7938.0, "BWR": 3000.0},
    "EPU+": {"PWR": 7789.0, "BWR": 2667.0},
}

# APEX screening defaults, USD2025 $/kWe of added capacity.
_DEFAULT: dict[str, dict[str, float]] = {
    "MUR": {"PWR": 5200.0, "BWR": 5200.0},
    "SPU": {"PWR": 5200.0, "BWR": 5200.0},
    "EPU": {"PWR": 5200.0, "BWR": 5200.0},
    "EPU+": {"PWR": 6400.0, "BWR": 5000.0},
}


def uprate_occ_per_kwe(
    category: UprateCategory,
    reactor_type: ReactorType = "PWR",
    source: OccSource = "Default",
) -> float:
    """Return Uprate OCC in USD2025 $/kWe of added capacity."""
    if source not in {"Default", "INL 2025"}:
        raise ValueError(
            "source must be 'Default' or 'INL 2025'; "
            f"got {source!r}"
        )

    if reactor_type not in {"PWR", "BWR"}:
        raise ValueError(
            "reactor_type must be 'PWR' or 'BWR'; "
            f"got {reactor_type!r}"
        )

    table = _INL_2025 if source == "INL 2025" else _DEFAULT

    if category not in table:
        raise ValueError(f"unknown Uprate category {category!r}")

    return table[category][reactor_type]


def classify_uprate_type(
    uprate_pct: float,
    reactor_type: str = "PWR",
) -> str:
    """Classify an Uprate fraction as MUR, SPU, EPU, or EPU+."""
    if reactor_type not in {"PWR", "BWR"}:
        raise ValueError(
            "reactor_type must be 'PWR' or 'BWR'; "
            f"got {reactor_type!r}"
        )

    if uprate_pct < 0:
        raise ValueError("uprate_pct must be non-negative")

    if uprate_pct <= 0.02:
        return "MUR"

    if uprate_pct < 0.07:
        return "SPU"

    if reactor_type == "PWR":
        if uprate_pct <= 0.20:
            return "EPU"
        if uprate_pct <= 0.25:
            return "EPU+"
        return "EXCEEDS MAX"

    if uprate_pct <= 0.25:
        return "EPU"

    if uprate_pct <= 0.30:
        return "EPU+"

    return "EXCEEDS MAX"


@dataclass(frozen=True)
class UprateStrategyResult:
    """Calculated metrics for one Uprate strategy."""

    strategy: str
    applicable: bool
    n_units_uprated: int
    uprate_pct: float
    uprate_type: str
    per_unit_uprate_mwe: float
    total_uprate_mwe: float
    post_uprate_plant_mwe: float
    occ_base_per_kwe: float
    occ_1st_unit_per_kwe: float
    effective_avg_occ_per_kwe: float
    tci_all_at_once_per_kwe: float
    tci_effective_phased_per_kwe: float
    est_site_om_per_mwh: float
    vom_per_mwh: float
    fuel_per_mwh: float
    fom_per_kwe_yr: float
    annual_fom_million: float
    annual_gen_mwh: float
    modes: ModeResults


def _resolve_strategy_sizing(
    inp: ScenarioInput,
    strategy: str,
) -> tuple[str, bool, int, float]:
    """Return normalized strategy, applicability, unit count, and fraction."""
    strategy = normalize_uprate_strategy(strategy)

    n_site = inp.technical.n_units
    p_unit = inp.technical.unit_capacity_mwe

    # Uprate has a scenario-specific 100 MWe default. The canonical
    # constructor supplies it explicitly; this fallback protects direct
    # ScenarioInput construction.
    dc_load = (
        inp.dc_peak_load_mwe
        if inp.dc_peak_load_mwe is not None
        else 100.0
    )

    if strategy == "1U":
        return strategy, True, 1, dc_load / p_unit

    if strategy == "2U":
        if n_site < 2:
            return strategy, False, 0, 0.0
        return strategy, True, 2, dc_load / (2.0 * p_unit)

    if strategy == "3U":
        if n_site < 3:
            return strategy, False, 0, 0.0
        return strategy, True, 3, dc_load / (3.0 * p_unit)

    return strategy, True, n_site, dc_load / (n_site * p_unit)


def _unavailable_strategy(
    strategy: str,
    pre_uprate_plant_mwe: float,
) -> UprateStrategyResult:
    """Return a zero-valued result for a strategy unavailable at the site."""
    return UprateStrategyResult(
        strategy=strategy,
        applicable=False,
        n_units_uprated=0,
        uprate_pct=0.0,
        uprate_type="N/A",
        per_unit_uprate_mwe=0.0,
        total_uprate_mwe=0.0,
        post_uprate_plant_mwe=pre_uprate_plant_mwe,
        occ_base_per_kwe=0.0,
        occ_1st_unit_per_kwe=0.0,
        effective_avg_occ_per_kwe=0.0,
        tci_all_at_once_per_kwe=0.0,
        tci_effective_phased_per_kwe=0.0,
        est_site_om_per_mwh=0.0,
        vom_per_mwh=0.0,
        fuel_per_mwh=0.0,
        fom_per_kwe_yr=0.0,
        annual_fom_million=0.0,
        annual_gen_mwh=0.0,
        modes=ModeResults(),
    )


def evaluate_strategy(
    inp: ScenarioInput,
    strategy: str = "1U",
    *,
    occ_source: str | None = None,
) -> UprateStrategyResult:
    """Evaluate one Uprate strategy numerically."""
    strategy = normalize_uprate_strategy(strategy)

    up_cfg: UprateInputs = inp.uprate

    if occ_source is not None:
        if occ_source not in {"Default", "INL 2025"}:
            raise ValueError(
                "occ_source must be 'Default' or 'INL 2025'; "
                f"got {occ_source!r}"
            )
        up_cfg = replace(up_cfg, occ_source=occ_source)

    if inp.dollar_year != "USD2025":
        raise ValueError(
            "The Uprate scenario is currently defined in USD2025 only; "
            f"got dollar_year={inp.dollar_year!r}"
        )

    (
        strategy,
        applicable,
        n_uprated,
        uprate_pct,
    ) = _resolve_strategy_sizing(inp, strategy)

    tech = inp.technical
    p_unit = tech.unit_capacity_mwe
    n_site = tech.n_units
    pre_cap_mwe = p_unit * n_site

    if not applicable:
        return _unavailable_strategy(strategy, pre_cap_mwe)

    uprate_type = classify_uprate_type(
        uprate_pct,
        up_cfg.reactor_type,
    )

    if uprate_type == "EXCEEDS MAX":
        raise ValueError(
            f"strategy {strategy!r} gives uprate_pct={uprate_pct:.2%}, "
            f"which exceeds the maximum Uprate limit for "
            f"{up_cfg.reactor_type}"
        )

    occ_base = uprate_occ_per_kwe(
        uprate_type,
        reactor_type=up_cfg.reactor_type,
        source=up_cfg.occ_source,
    )

    # External OCC is the USD2025 first-unit/BOAK base. Learning and
    # multi-unit savings remain active downstream.
    occ_1st = (
        inp.overrides.occ[1]
        if inp.overrides.occ[0]
        else occ_base
    )

    per_unit_mw = p_unit * uprate_pct
    total_uprate_mw = per_unit_mw * n_uprated
    post_plant_mw = pre_cap_mwe + total_uprate_mw

    cf = plant.capacity_factor(tech)
    annual_gen_mwh = total_uprate_mw * 8760.0 * cf

    dc_load_mwe = (
        inp.dc_peak_load_mwe
        if inp.dc_peak_load_mwe is not None
        else 100.0
    )
    dc_lf = datacenter.dc_load_factor(inp.cop)
    dc_consumption_mwh = dc_load_mwe * 8760.0 * dc_lf
    export_volume_mwh = annual_gen_mwh - dc_consumption_mwh

    fin = inp.financial
    tax = inp.tax

    wacc_op_nom, wacc_con_nom, wacc_real = finance.wacc(fin)

    schedule = tax_credits.resolved_schedule(tax)
    pvd_value = macrs.pvd(schedule, wacc_op_nom)
    itc_eff = tax_credits.effective_itc_rate(tax)
    profin = tax_credits.profin_factor(
        fin.tax_rate,
        pvd_value,
        itc_eff,
    )

    crf_life = finance.crf(wacc_real, tech.project_life_yr)
    crf_ppa = finance.crf(wacc_real, tech.ppa_duration_yr)
    crf_10 = finance.crf(wacc_real, 10)

    fcr_life = finance.fcr(crf_life, profin)
    fcr_ppa = finance.fcr(crf_ppa, profin)

    raw_ptc = tax_credits.raw_ptc(tax)
    ptc_eff_60 = tax_credits.effective_levelized_ptc(
        raw_ptc,
        fin.tax_rate,
        crf_life,
        crf_10,
    )
    ptc_eff_ppa = tax_credits.effective_levelized_ptc(
        raw_ptc,
        fin.tax_rate,
        crf_ppa,
        crf_10,
    )

    gcc = (
        inp.overrides.gcc[1]
        if inp.overrides.gcc[0]
        else inp.gcc_dollar_per_kwe * USD2025_MULTIPLIER
    )

    cff_value = occ_mod.even_cff(
        inp.construction_duration_years,
        wacc_con_nom,
        fin.tax_rate,
    )
    drawdown_weights = occ_mod.even_cff_weights(
        inp.construction_duration_years
    )

    m_all = occ_mod.m_all_factor(
        n_uprated,
        inp.apply_multi_unit_saving,
    )

    tci_all_kwe = occ_mod.tci_all_at_once_per_kwe(
        occ_1st,
        m_all,
        gcc,
        cff_value,
    )
    capex_all_million = (
        tci_all_kwe * total_uprate_mw * 1000.0 / 1.0e6
    )

    # Uprate defaults to no separately credited residual value because
    # the modification is attached to an existing host plant.
    rv_pct = (
        inp.residual_value_pct
        if inp.residual_value_pct is not None
        else 0.0
    )
    rv_tau = residual.rv_at_tau_per_kwe(
        tci_all_kwe,
        rv_pct,
    )
    pv0_rv = residual.pv0_rv_million(
        rv_tau,
        total_uprate_mw,
        wacc_real,
        tech.ppa_duration_yr,
    )
    capex_net_million = residual.tci_net_million(
        capex_all_million,
        pv0_rv,
    )

    vom_mwh = (
        inp.overrides.vom[1]
        if inp.overrides.vom[0]
        else 2.80 * USD2025_MULTIPLIER
    )

    fuel_mwh = (
        inp.overrides.fuel[1]
        if inp.overrides.fuel[0]
        else (
            10.30
            * USD2025_MULTIPLIER
            * up_cfg.fuel_multiplier
        )
    )
    total_vom_mwh = vom_mwh + fuel_mwh

    if inp.overrides.fom[0]:
        fom_kwe = inp.overrides.fom[1]
        est_site_om_mwh = (
            fom_kwe / (8.760 * cf)
            + vom_mwh
        )
    else:
        multi_om = FOM_MULTI_A / n_site + FOM_MULTI_B
        weighted_capacity = (
            n_uprated * (p_unit + per_unit_mw) ** 0.72
            + (n_site - n_uprated) * p_unit**0.72
        )
        est_site_om_mwh = (
            USD2025_MULTIPLIER
            * 181.0
            * multi_om
            * weighted_capacity
            / post_plant_mw
        )
        fom_kwe = (
            (est_site_om_mwh - vom_mwh)
            * 8.760
            * cf
            * up_cfg.fom_multiplier
        )

    fom_million = (
        fom_kwe * total_uprate_mw * 1000.0 / 1.0e6
    )

    m2_contracted_mw = (
        inp.contracted_power_per_unit_mwe * n_uprated
        if inp.contracted_power_per_unit_mwe is not None
        else total_uprate_mw
    )

    mode1_std = lcoe.mode1_lcoe_std(
        capex_all_million,
        fcr_life,
        fom_million,
        annual_gen_mwh,
        total_vom_mwh,
        ptc_eff_60,
    )

    mode2_std = lcoe.mode2_two_part_std(
        capex_net_million,
        fcr_ppa,
        fom_million,
        m2_contracted_mw,
        cf,
        total_vom_mwh,
        ptc_eff_ppa,
    )

    m2_total_req_million = (
        capex_net_million * fcr_ppa
        + fom_million
    )

    mode3_std = lcoe.mode3_shared_risk_std(
        m2_total_req_million,
        annual_gen_mwh,
        dc_consumption_mwh,
        export_volume_mwh,
        inp.grid_price_per_mwh,
        total_vom_mwh,
        ptc_eff_ppa,
    )

    blended_wacc = (
        inp.dc_ownership_share * inp.dc_cost_of_capital_real
        + (1.0 - inp.dc_ownership_share) * wacc_real
    )
    blended_crf = finance.crf(
        blended_wacc,
        tech.project_life_yr,
    )

    mankala_base = lcoe.mode4_mankala_base(
        capex_all_million,
        blended_crf,
        profin,
        fom_million,
        annual_gen_mwh,
        total_vom_mwh,
        ptc_eff_60,
    )
    mode4_std = lcoe.mode4_mankala_std(
        mankala_base,
        mode1_std,
        inp.dc_ownership_share,
    )

    dcf_inputs = dcf_mod.DcfInputs(
        n_units=n_uprated,
        phasing=inp.phasing_strategy,
        interval_months=inp.phasing_interval_months,
        construction_years=inp.construction_duration_years,
        life_years=tech.project_life_yr,
        ppa_duration_years=tech.ppa_duration_yr,
        occ_1st=occ_1st,
        gcc=gcc,
        cff=cff_value,
        profin=profin,
        wacc_real=wacc_real,
        unit_cap_mwe=per_unit_mw,
        total_cap_mwe=total_uprate_mw,
        annual_gen_total_mwh=annual_gen_mwh,
        annual_fom_dollars=fom_million * 1.0e6,
        total_vom_per_mwh=total_vom_mwh,
        rv_pct=rv_pct,
        m2_contracted_mw=m2_contracted_mw,
        dc_load_mwe=dc_load_mwe,
        dc_lf=dc_lf,
        grid_price_per_mwh=inp.grid_price_per_mwh,
        raw_ptc_per_mwh=raw_ptc,
        tax_rate=fin.tax_rate,
        learning_rate=up_cfg.learning_rate,
        apply_multi_unit_saving=inp.apply_multi_unit_saving,
        ext_occ_enabled=inp.overrides.occ[0],
        ext_occ_value=inp.overrides.occ[1],
        drawdown_weights=drawdown_weights,
    )

    occ_units = dcf_mod.unit_occ_vector(dcf_inputs)
    effective_avg_occ = sum(occ_units) / len(occ_units)
    tci_phased_kwe = (
        effective_avg_occ + gcc
    ) * cff_value

    (
        mode1_phased,
        mode2_phased,
        mode3_phased,
        mode4_phased,
    ) = dcf_mod.phased_modes(
        dcf_inputs,
        mankala_base,
        inp.dc_ownership_share,
    )

    # Optional BESS storage adder (off by default -> prices unchanged). As in the
    # Uprate workbook, the battery is sized on the incremental uprated capacity,
    # and the same adder applies to the standard and phased price of each mode.
    adders = storage_mod.storage_adders(
        inp.storage,
        total_cap_mwe=total_uprate_mw,
        cf=cf,
        gen_mwh=annual_gen_mwh,
        contracted_mwh=m2_contracted_mw * 8760.0 * cf,
        dc_consumption_mwh=dc_consumption_mwh,
        wacc_real=wacc_real,
        wacc_nom_op=wacc_op_nom,
        wacc_nom_con=wacc_con_nom,
        inflation=fin.inflation,
        tax_rate=fin.tax_rate,
        project_life_yr=tech.project_life_yr,
        ppa_duration_yr=tech.ppa_duration_yr,
        dc_ownership_share=inp.dc_ownership_share,
        dc_coc_real=inp.dc_cost_of_capital_real,
        dollar_year=inp.dollar_year,
    )
    a1, a2, a3, a4 = (adders[m] for m in ("mode1", "mode2", "mode3", "mode4"))

    modes = ModeResults(
        mode1_lcoe_std=mode1_std + a1,
        mode1_lcoe_phased=mode1_phased + a1,
        mode2_ppa_std=mode2_std + a2,
        mode2_ppa_phased=mode2_phased + a2,
        mode3_ppa_std=mode3_std + a3,
        mode3_ppa_phased=mode3_phased + a3,
        mode4_ppa_std=mode4_std + a4,
        mode4_ppa_phased=mode4_phased + a4,
    )

    return UprateStrategyResult(
        strategy=strategy,
        applicable=True,
        n_units_uprated=n_uprated,
        uprate_pct=uprate_pct,
        uprate_type=uprate_type,
        per_unit_uprate_mwe=per_unit_mw,
        total_uprate_mwe=total_uprate_mw,
        post_uprate_plant_mwe=post_plant_mw,
        occ_base_per_kwe=occ_base,
        occ_1st_unit_per_kwe=occ_1st,
        effective_avg_occ_per_kwe=effective_avg_occ,
        tci_all_at_once_per_kwe=tci_all_kwe,
        tci_effective_phased_per_kwe=tci_phased_kwe,
        est_site_om_per_mwh=est_site_om_mwh,
        vom_per_mwh=vom_mwh,
        fuel_per_mwh=fuel_mwh,
        fom_per_kwe_yr=fom_kwe,
        annual_fom_million=fom_million,
        annual_gen_mwh=annual_gen_mwh,
        modes=modes,
    )


def evaluate_all_strategies(
    inp: ScenarioInput,
    strategies: tuple[str, ...] = ("1U", "2U", "3U", "All"),
    *,
    occ_source: str | None = None,
) -> dict[str, UprateStrategyResult]:
    """Evaluate each requested Uprate strategy."""
    normalized = tuple(
        normalize_uprate_strategy(strategy)
        for strategy in strategies
    )

    return {
        strategy: evaluate_strategy(
            inp,
            strategy,
            occ_source=occ_source,
        )
        for strategy in normalized
    }


def compute(
    inp: ScenarioInput,
    *,
    occ_source: str | None = None,
) -> ModeResults:
    """Evaluate the selected Uprate strategy without writing a workbook."""
    selected_strategy = normalize_uprate_strategy(
        inp.uprate.report_strategy
    )
    return evaluate_strategy(
        inp,
        selected_strategy,
        occ_source=occ_source,
    ).modes


def build(
    inp: ScenarioInput,
    strategies: tuple[str, ...] = ("1U", "2U", "3U", "All"),
    occ_source: str | None = None,
    out_path: str | None = None,
) -> ScenarioResult:
    """Evaluate Uprate and optionally write a numeric summary workbook."""
    normalized_strategies = tuple(
        normalize_uprate_strategy(strategy)
        for strategy in strategies
    )
    selected_strategy = normalize_uprate_strategy(
        inp.uprate.report_strategy
    )

    if selected_strategy not in normalized_strategies:
        raise ValueError(
            f"selected Uprate strategy {selected_strategy!r} "
            f"is not in requested strategies "
            f"{normalized_strategies!r}"
        )

    strategy_result = evaluate_strategy(
        inp,
        selected_strategy,
        occ_source=occ_source,
    )

    result = ScenarioResult(
        modes=strategy_result.modes,
        occ_1st_unit_per_kwe=(
            strategy_result.occ_1st_unit_per_kwe
        ),
        effective_avg_occ_per_kwe=(
            strategy_result.effective_avg_occ_per_kwe
        ),
        tci_all_at_once_per_kwe=(
            strategy_result.tci_all_at_once_per_kwe
        ),
        capacity_factor=plant.capacity_factor(inp.technical),
        total_cap_mwe=strategy_result.total_uprate_mwe,
        gcc_per_kwe=(
            inp.overrides.gcc[1]
            if inp.overrides.gcc[0]
            else inp.gcc_dollar_per_kwe * USD2025_MULTIPLIER
        ),
        xlsx_path=None,
        notes=(
            f"Uprate strategy: {selected_strategy}; "
            f"category: {strategy_result.uprate_type}.",
            "Uprate capital and generation are reported on the "
            "incremental added-capacity basis.",
        ),
    )

    if out_path is not None:
        from apex.reporting.writer import write_summary_workbook

        write_summary_workbook(
            inp,
            result,
            "uprate",
            out_path,
        )
        result = replace(result, xlsx_path=out_path)

    return result

"""100-column annual DCF engine for phased pricing modes.

The timeline spans 100 project years and models a configurable operating life,
canonically 60 years, for each commissioned unit.

Reference: APEX Technical Documentation,
§7.8 DCF Implementation of Residual Value, and §6 Pricing Mode Formulations.

Builds per-year cashflow arrays over a 100-year horizon from the per-unit
commissioning schedule, then levelizes via NPV (discounted at the real
operational WACC) exactly as the spreadsheet's Cash Flow DCF sheet does:

    Mode 1 phased (B9)  = -( NPV(raw_occ)*(1+w) + NPV(FOM) + NPV(VOM) + NPV(PTC) ) / NPV(gen)
    Mode 2 phased (B11) = ( -NPV(raw_occ)*(1+w) - NPV(RVcredit) - NPV(PPA_FOM) - NPV(PTC) )
                          / NPV(PPA_contracted_gen) + total_vom
    Mode 3 phased (B13) = ( ...Mode2 numerator... + total_vom*NPV(PPA_plant_gen)
                            - NPV(PPA_settlement) ) / NPV(PPA_DC_consumption)
    Mode 4 phased       = dc_share*mankala_base + (1-dc_share)*Mode1_phased

Excel NPV(rate, X[1..H]) = sum_{t=1..H} X[t]/(1+rate)^t  (first element discounted one period).
The '*(1+w)' factor shifts the capital outflow to a start-of-period convention.
"""

from __future__ import annotations

from dataclasses import dataclass
from apex.core.constants import OCC_BATCH_LEARNING_EXP

HORIZON_YEARS = 100


@dataclass(frozen=True)
class DcfInputs:
    n_units: int
    phasing: str
    interval_months: int
    construction_years: int
    life_years: int
    ppa_duration_years: int
    occ_1st: float               # $/kWe (1st unit, already vintage-scaled)
    gcc: float                   # $/kWe
    cff: float
    profin: float
    wacc_real: float
    unit_cap_mwe: float
    total_cap_mwe: float
    annual_gen_total_mwh: float  # m1_gen (whole fleet)
    annual_fom_dollars: float    # total annual fixed O&M, full $
    total_vom_per_mwh: float
    rv_pct: float
    m2_contracted_mw: float      # total contracted capacity (= dc peak load)
    dc_load_mwe: float
    dc_lf: float
    grid_price_per_mwh: float
    raw_ptc_per_mwh: float
    tax_rate: float
    learning_rate: float
    apply_multi_unit_saving: bool
    ext_occ_enabled: bool
    ext_occ_value: float
    drawdown_weights: tuple[float, ...]  # CFF weights for this construction duration


def _npv(rate: float, arr: list[float]) -> float:
    """Excel NPV: first element discounted by one period."""
    return sum(x / (1 + rate) ** (t + 1) for t, x in enumerate(arr))


def _unit_start_years(d: DcfInputs) -> list[int]:
    import math
    n = d.n_units
    if d.phasing == "All at once":
        return [1] * n
    starts = []
    if d.phasing == "Two-phase":
        b1 = math.ceil(n / 2)
        for u in range(1, n + 1):
            starts.append(1 if u <= b1 else 1 + int(d.interval_months / 12))
    elif d.phasing == "Three-phase":
        b1 = math.ceil(n / 3)
        b2 = math.ceil((n - b1) / 2)
        for u in range(1, n + 1):
            if u <= b1:
                starts.append(1)
            elif u <= b1 + b2:
                starts.append(1 + int(d.interval_months / 12))
            else:
                starts.append(1 + int(2 * d.interval_months / 12))
    else:  # One by one
        for u in range(1, n + 1):
            starts.append(1 + int((u - 1) * d.interval_months / 12))
    return starts


def _unit_occ(
    d: DcfInputs,
    u_index1: int,
    batch_idx: int,
) -> float:
    """Return per-unit OCC with learning and multi-unit savings."""
    import math

    base_occ = (
        d.ext_occ_value
        if d.ext_occ_enabled
        else d.occ_1st
    )
    log_f = math.log(1 - d.learning_rate, 2)
    msave = (
        (u_index1 ** OCC_BATCH_LEARNING_EXP) / u_index1
        if d.apply_multi_unit_saving
        else 1.0
    )

    return base_occ * (batch_idx ** log_f) * msave

def unit_occ_vector(d: DcfInputs) -> tuple[float, ...]:
    """Return the unit OCC vector used by the phased DCF."""
    return tuple(
        _unit_occ(d, unit, _batch_index(d, unit))
        for unit in range(1, d.n_units + 1)
    )

def _batch_index(d: DcfInputs, u_index1: int) -> int:
    import math
    n = d.n_units
    if d.phasing == "All at once":
        return 1
    if d.phasing == "Two-phase":
        b1 = math.ceil(n / 2)
        return 1 if u_index1 <= b1 else 2
    if d.phasing == "Three-phase":
        b1 = math.ceil(n / 3)
        b2 = math.ceil((n - b1) / 2)
        return 1 if u_index1 <= b1 else (2 if u_index1 <= b1 + b2 else 3)
    return u_index1


def phased_modes(d: DcfInputs, mankala_base: float, dc_share: float) -> tuple[float, float, float, float]:
    """Return (mode1_phased, mode2_phased, mode3_phased, mode4_phased)."""
    H = HORIZON_YEARS
    starts = _unit_start_years(d)
    occ_units = list(unit_occ_vector(d))
    unit_gen = d.annual_gen_total_mwh / d.n_units
    fom_per_unit = d.annual_fom_dollars / d.n_units
    capital_scale = d.unit_cap_mwe * 1000 * d.profin
    cd, life, ppa = d.construction_years, d.life_years, d.ppa_duration_years

    raw_occ = [0.0] * H
    fom = [0.0] * H
    vom = [0.0] * H
    ptc = [0.0] * H
    gen = [0.0] * H
    ppa_gen_contracted = [0.0] * H
    ppa_fom = [0.0] * H
    ppa_plant_gen = [0.0] * H
    ppa_export_rev = [0.0] * H
    ppa_dc_cons = [0.0] * H
    rv_credit = [0.0] * H

    for idx in range(H):
        yr = idx + 1
        occ_sum = 0.0
        ppa_units_online = 0
        for u in range(d.n_units):
            s = starts[u]
            cost_kwe = occ_units[u] + d.gcc
            # construction-period capital drawdown
            if cd > 0:
                if s <= yr < s + cd:
                    w_idx = yr - s  # 0-based into drawdown weights
                    if 0 <= w_idx < len(d.drawdown_weights):
                        occ_sum += cost_kwe * d.drawdown_weights[w_idx]
            else:
                if yr == s:
                    occ_sum += cost_kwe
            # operating flags
            if s + cd <= yr < s + cd + life:
                gen[idx] += unit_gen
                fom[idx] += -fom_per_unit
            if s + cd <= yr < s + cd + 10:
                ptc[idx] += unit_gen * (d.raw_ptc_per_mwh / (1 - d.tax_rate))
            if s + cd <= yr < s + cd + ppa:
                ppa_gen_contracted[idx] += unit_gen
                ppa_fom[idx] += -fom_per_unit
                ppa_units_online += 1
            if yr == s + cd + ppa:
                rv_credit[idx] += cost_kwe * d.cff * capital_scale * d.rv_pct
        raw_occ[idx] = -occ_sum * capital_scale
        vom[idx] = -gen[idx] * d.total_vom_per_mwh
        # Mode-2 contracted generation scales by contracted-MW / total-MW
        ppa_gen_contracted[idx] *= (d.m2_contracted_mw / d.total_cap_mwe)
        # Mode-3 DC consumption ramps with commissioned units, capped at DC peak
        if ppa_units_online > 0:
            ppa_dc_cons[idx] = min(ppa_units_online * d.unit_cap_mwe, d.dc_load_mwe) * d.dc_lf * 8760
        # export/backup settlement vs the (pre-scale) PPA plant generation
        ppa_plant_gen[idx] = ppa_units_online * unit_gen
        ppa_export_rev[idx] = (ppa_plant_gen[idx] - ppa_dc_cons[idx]) * d.grid_price_per_mwh

    w = d.wacc_real
    npv_occ = _npv(w, raw_occ) * (1 + w)
    npv_fom = _npv(w, fom)
    npv_vom = _npv(w, vom)
    npv_ptc = _npv(w, ptc)
    npv_gen = _npv(w, gen)

    mode1 = -(npv_occ + npv_fom + npv_vom + npv_ptc) / npv_gen

    npv_rv = _npv(w, rv_credit)
    npv_ppa_fom = _npv(w, ppa_fom)
    npv_ppa_gen = _npv(w, ppa_gen_contracted)
    mode2 = (-npv_occ - npv_rv - npv_ppa_fom - npv_ptc) / npv_ppa_gen + d.total_vom_per_mwh

    # Mode 3 full underwrite: VOM/fuel on PPA-term nuclear generation (positive
    # cost), full plant PTC, signed settlement; no trailing per-DC-MWh VOM adder.
    npv_export = _npv(w, ppa_export_rev)
    npv_dc_cons = _npv(w, ppa_dc_cons)
    npv_ppa_plant_gen = _npv(w, ppa_plant_gen)
    mode3 = (
        -npv_occ
        - npv_rv
        - npv_ppa_fom
        + d.total_vom_per_mwh * npv_ppa_plant_gen
        - npv_ptc
        - npv_export
    ) / npv_dc_cons

    mode4 = dc_share * mankala_base + (1 - dc_share) * mode1
    return mode1, mode2, mode3, mode4

"""Operations & maintenance: total O&M, variable O&M, fuel, fixed O&M.
Honors ExternalOverrides.

Reference: APEX Technical Documentation,
§4.1 Total O&M, §4.2 Variable O&M and Fuel, §4.3 Fixed O&M.

Validated against the APEX reference value (1000 MWe, 1 unit, USD2025, CF 92.74%):
    Est Total O&M = 181*1000^-0.28*(0.53/1+0.47)*1.1 = 28.78 $/MWh
    VOM = 2.8*1.1 = 3.08 ; Fuel = 10.3*1.1 = 11.33 $/MWh
    Fixed O&M = (28.78 - 3.08)*8.760*0.927368 = 208.78 $/kWe-yr
"""

from __future__ import annotations

from apex.io.inputs import ScenarioInput
from apex.core.occ import dollar_multiplier


def est_total_om(inp: ScenarioInput) -> float:
    """Return estimated total O&M in $/MWh."""
    fom_enabled, fom_value = inp.overrides.fom

    if fom_enabled:
        from apex.core.plant import capacity_factor

        cf = capacity_factor(inp.technical)
        return (
            fom_value / (8.760 * cf)
            + vom_per_mwh(inp)
        )

    p = inp.technical.unit_capacity_mwe
    n = inp.technical.n_units
    mult = dollar_multiplier(inp.dollar_year)

    base = (
        248.6 * p ** -0.305
        if inp.om_projection == "Conservative"
        else 181 * p ** -0.28
    )

    return base * (0.53 / n + 0.47) * mult


def vom_per_mwh(inp: ScenarioInput) -> float:
    """Variable O&M ($/MWh). Honors ExternalOverrides.vom."""
    enabled, value = inp.overrides.vom
    if enabled:
        return value
    p = inp.technical.unit_capacity_mwe
    proj = inp.om_projection
    if p >= 1000:
        v = 1.9 if proj == "Advanced" else 3.4 if proj == "Conservative" else 2.8
    else:
        v = 2.2 if proj == "Advanced" else 2.8 if proj == "Conservative" else 2.6
    return v * dollar_multiplier(inp.dollar_year)


def fuel_per_mwh(inp: ScenarioInput) -> float:
    """Fuel cost ($/MWh). Honors ExternalOverrides.fuel."""
    enabled, value = inp.overrides.fuel
    if enabled:
        return value
    p = inp.technical.unit_capacity_mwe
    proj = inp.om_projection
    if p >= 1000:
        f = 9.1 if proj == "Advanced" else 11.3 if proj == "Conservative" else 10.3
    else:
        f = 10.0 if proj == "Advanced" else 12.1 if proj == "Conservative" else 11.0
    return f * dollar_multiplier(inp.dollar_year)

def resolve_fixed_om_per_kwe_yr(
    inp: ScenarioInput,
    capacity_factor: float,
    *,
    est_total_om_mwh: float,
    vom_mwh: float,
) -> float:
    """Resolve fixed O&M from scenario-specific cost components.

    An enabled external FOM override directly replaces the internal fixed
    O&M calculation, including an explicit zero value. Otherwise, fixed O&M
    is derived from the supplied scenario-specific total and variable O&M.
    """
    enabled, value = inp.overrides.fom
    if enabled:
        return value

    return (est_total_om_mwh - vom_mwh) * 8.760 * capacity_factor

def fixed_om_per_kwe_yr(
    inp: ScenarioInput,
    capacity_factor: float,
) -> float:
    """Return Greenfield fixed O&M in $/kWe-yr.

    An enabled external FOM override is used directly, including an explicit
    zero value. Otherwise, Greenfield internal O&M components are used.
    """
    return resolve_fixed_om_per_kwe_yr(
        inp,
        capacity_factor,
        est_total_om_mwh=est_total_om(inp),
        vom_mwh=vom_per_mwh(inp),
    )


def total_vom_per_mwh(inp: ScenarioInput) -> float:
    """Total variable cost ($/MWh) = VOM + Fuel."""
    return vom_per_mwh(inp) + fuel_per_mwh(inp)

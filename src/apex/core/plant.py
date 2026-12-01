"""Plant-level technical quantities: capacity factor, installed capacity, and
annual generation.

Reference: APEX Technical Documentation,
§5.1 Capacity Factor (Reactor).

Validated: CF = 18/(18+1) - 0.02 = 0.927368 ; Gen(1000 MWe, 1 unit) = 8,123,747 MWh.
"""

from __future__ import annotations

from apex.io.inputs import TechnicalInputs


def capacity_factor(tech: TechnicalInputs) -> float:
    """Final capacity factor = cycle/(cycle+outage) - unplanned_outage_fraction."""
    cf_calc = tech.refuel_cycle_months / (tech.refuel_cycle_months + tech.refuel_outage_months)
    return cf_calc - tech.unplanned_outage_frac


def total_capacity_mwe(tech: TechnicalInputs) -> float:
    """Total installed capacity = per-unit capacity * number of units."""
    return tech.unit_capacity_mwe * tech.n_units


def annual_generation_mwh(tech: TechnicalInputs) -> float:
    """Annual generation (MWh) = total capacity * 8760 * CF."""
    return total_capacity_mwe(tech) * 8760 * capacity_factor(tech)

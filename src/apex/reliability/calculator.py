"""Reliability math (headless, numeric).

Two models, selected by ReliabilityInputs.nuclear_role
------------------------------------------------------
PRIMARY -- legacy "nuclear-deficit" model (branch logic from
ireliability_calculator_v3_multiunits.py).  Nuclear carries the load; grid and
diesel are contingency backup covering the deficit from nuclear outages.
CAVEAT: the deficit is quantized to whole reactors
(max(0, base_needed - (N_a - k)) * S), so 3x300 MW against a 1000 MW load
reports a 300 MW deficit rather than the physical 100 MW.  Intentional legacy
parity, not a physical capacity model.

SECONDARY -- full-demand state enumeration.  Grid and diesel are part of
normal dispatch, so their outages are states, not just backup:

    P(fail) = sum_k Binom(k; N_a, FOR)
              * sum_{Ig,Id} P(Ig) P(Id) * 1[(N_a-k)S + Ig*G + Id*B < D]

N_a is supplied by the caller and means "operating-capable units".  The
calendar helpers derive it as commissioned units MINUS units in a scheduled
refueling outage, so forced outages apply only to the remainder.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from apex.reliability.inputs import ReliabilityInputs

#: Legacy Excel truncation of the binomial failure-state sum.  Retained ONLY
#: for workbook formula-size parity; the Python path enumerates every state by
#: default so no probability mass is silently discarded.
LEGACY_MAX_FAIL_STATES = 15
MAX_FAIL_STATES = LEGACY_MAX_FAIL_STATES  # Retained for existing imports.

#: MW slack when comparing available capacity with demand, so exactly matched
#: capacities are not called deficient by float representation error
#: (e.g. 3 * 2.3 == 6.8999999999999995, which must still cover a 6.9 MW load).
CAPACITY_TOLERANCE_MW = 1.0e-9

#: How a scenario converts total units into the active units it is assessed on.
#:
#:  "all_online"       every scenario unit is active (no refueling deduction).
#:                     NOT the legacy Table 1 rule.
#:  "legacy_mature"    exact legacy Table 1 policy:
#:                         Offline = refueling_duration_months
#:                         Active  = Total - Offline
#:                     NOTE: the legacy workbook uses a DURATION IN MONTHS as a
#:                     UNIT COUNT (column C is '=$B$7').  That is a dimensional
#:                     error, reproduced deliberately so ported scenario rows
#:                     match the legacy workbook.  Do not "fix" it without
#:                     re-baselining every reported number.
#:  "strict_refueling" legacy Table 3 policy:
#:                         Offline = ceil(Total * duration / cycle)
#:  "worst_month"      minimum of the monthly profile (commissioning ramp plus
#:                     the month-by-month refueling calendar).
RecommendationBasis = Literal[
    "all_online", "legacy_mature", "strict_refueling", "worst_month",
]

#: Runtime-checkable counterpart to RecommendationBasis (Literal is static
#: typing only).  Single source of truth for CLI and report validation.
RECOMMENDATION_BASES: tuple[RecommendationBasis, ...] = (
    "all_online", "legacy_mature", "strict_refueling", "worst_month",
)


def _clamp_probability(value: float) -> float:
    """Guard against tiny floating-point excursions outside [0, 1]."""
    return min(1.0, max(0.0, value))


def _validate_basis(basis: str) -> None:
    if basis not in RECOMMENDATION_BASES:
        raise ValueError(
            f"unknown recommendation basis {basis!r}; "
            f"expected one of {list(RECOMMENDATION_BASES)}"
        )


# ===================================================================== #
# PRIMARY model
# ===================================================================== #
def backup_fail_prob(deficit: float, grid_cap: float, grid_rel: float,
                     diesel_cap: float, diesel_fail: float) -> float:
    """P(backup fails | deficit MW). Mirrors the legacy exclusive branches."""
    if deficit <= 0:
        return 0.0
    if deficit <= min(grid_cap, diesel_cap):
        return (1 - grid_rel) * diesel_fail        # either alone covers
    if deficit <= grid_cap:
        return 1 - grid_rel                        # only grid can cover
    if deficit <= diesel_cap:
        return diesel_fail                         # only diesel can cover
    if deficit <= grid_cap + diesel_cap:
        return 1 - grid_rel * (1 - diesel_fail)    # need both
    return 1.0                                     # nothing covers


def p_system_fail_state(active: int, base_needed: int, reactor_size: float,
                        grid_cap: float, grid_rel: float, diesel_cap: float,
                        diesel_fail: float, nuc_for: float,
                        max_k: int | None = None) -> float:
    """PRIMARY: P(system fail) given `active` operating-capable units.

    max_k=None enumerates all states (default).  Pass LEGACY_MAX_FAIL_STATES
    to reproduce the truncated workbook formula.
    """
    if active < 0:
        raise ValueError("active must be non-negative")
    if max_k is not None and max_k < 0:
        raise ValueError("max_k must be non-negative or None")
    kmax = active if max_k is None else min(active, max_k)
    total = 0.0
    for k in range(kmax + 1):
        pmf = math.comb(active, k) * nuc_for ** k * (1 - nuc_for) ** (active - k)
        deficit = max(0, base_needed - (active - k)) * reactor_size
        total += pmf * backup_fail_prob(deficit, grid_cap, grid_rel,
                                        diesel_cap, diesel_fail)
    return _clamp_probability(total)


def p_system_failure_primary(inp: ReliabilityInputs, active_nuclear_units: int,
                             max_k: int | None = None) -> float:
    """PRIMARY model wired to the input contract."""
    return p_system_fail_state(
        active_nuclear_units, inp.base_units_needed(), inp.reactor_size_mw,
        inp.grid_import_capacity_mw, inp.grid_reliability,
        inp.diesel_total_capacity_mw, inp.diesel_fail_to_start,
        inp.nuc_forced_outage_rate, max_k=max_k)


# ===================================================================== #
# SECONDARY model
# ===================================================================== #
def p_system_failure_secondary(inp: ReliabilityInputs,
                               active_nuclear_units: int) -> float:
    """P(total available capacity < peak demand).

    `active_nuclear_units` must already exclude uncommissioned units and units
    in a scheduled refueling outage; forced outages apply to the remainder.
    Nuclear, grid and diesel availability are independent; grid and aggregate
    diesel capacity are binary (fully available or fully down).
    """
    if active_nuclear_units < 0:
        raise ValueError("active_nuclear_units must be non-negative")

    demand_mw = inp.peak_demand_mw
    reactor_size_mw = inp.reactor_size_mw
    nuclear_for = inp.nuc_forced_outage_rate

    grid_states = (
        (inp.grid_import_capacity_mw, inp.grid_reliability),
        (0.0, 1.0 - inp.grid_reliability),
    )
    diesel_states = (
        (inp.diesel_total_capacity_mw, 1.0 - inp.diesel_unavailability),
        (0.0, inp.diesel_unavailability),
    )

    failure_probability = 0.0
    for failed_units in range(active_nuclear_units + 1):
        available_units = active_nuclear_units - failed_units
        p_nuclear = (
            math.comb(active_nuclear_units, failed_units)
            * nuclear_for ** failed_units
            * (1.0 - nuclear_for) ** available_units
        )
        if p_nuclear == 0.0:
            continue
        nuclear_mw = available_units * reactor_size_mw
        for grid_mw, p_grid in grid_states:
            for diesel_mw, p_diesel in diesel_states:
                available_mw = nuclear_mw + grid_mw + diesel_mw
                if available_mw + CAPACITY_TOLERANCE_MW < demand_mw:
                    failure_probability += p_nuclear * p_grid * p_diesel

    return _clamp_probability(failure_probability)


def system_reliability_secondary(inp: ReliabilityInputs,
                                 active_nuclear_units: int) -> float:
    return _clamp_probability(
        1.0 - p_system_failure_secondary(inp, active_nuclear_units))


# ===================================================================== #
# Role dispatch
# ===================================================================== #
def base_units_needed(inp: ReliabilityInputs) -> int:
    """Nominal nuclear fleet required by the configured role."""
    return inp.base_units_needed()


def fleet_size(inp: ReliabilityInputs, total_units: int | None = None) -> int:
    """Resolve an explicit scenario fleet size, defaulting to the role's base."""
    if total_units is None:
        return inp.base_units_needed()
    if total_units < 0:
        raise ValueError("total_units must be non-negative")
    return total_units


def p_system_failure_for_active(inp: ReliabilityInputs, active: int) -> float:
    """P(system fail) in a month with `active` operating-capable units."""
    if inp.is_secondary():
        return p_system_failure_secondary(inp, active)
    return p_system_failure_primary(inp, active)


def reliability_for_active(inp: ReliabilityInputs, active: int) -> float:
    return _clamp_probability(1.0 - p_system_failure_for_active(inp, active))


def system_reliability(inp: ReliabilityInputs,
                       total_units: int | None = None) -> float:
    """All-units-online reliability (no refueling deduction).

    This is NOT the legacy Reserve 0 value; use scenario_reliability(
    basis="legacy_mature") for workbook scenario parity.
    """
    return reliability_for_active(inp, fleet_size(inp, total_units))


def p_system_failure(inp: ReliabilityInputs,
                     total_units: int | None = None) -> float:
    return _clamp_probability(1.0 - system_reliability(inp, total_units))


# ===================================================================== #
# Commissioning + refueling calendars
# ===================================================================== #
def unit_start_months(inp: ReliabilityInputs,
                      total_units: int | None = None) -> list[int]:
    """0-based project month in which each scenario unit comes online.

    The first `starting_nuclear_batch` units start together at
    (first_nuclear_start_year - 1) * 12; each later unit follows
    `commissioning_interval_months` after the previous one.
    """
    units = fleet_size(inp, total_units)
    start_month = (inp.first_nuclear_start_year - 1) * 12
    interval = inp.commissioning_interval_months
    batch = min(inp.starting_nuclear_batch, units)
    return [
        start_month if index < batch
        else start_month + (index - batch + 1) * interval
        for index in range(units)
    ]


def active_units_by_month(inp: ReliabilityInputs,
                          total_units: int | None = None) -> list[int]:
    """Commissioned units per project month (refueling NOT deducted)."""
    starts = unit_start_months(inp, total_units)
    return [sum(start <= month for start in starts)
            for month in range(inp.num_months())]


def refueling_units_by_month(inp: ReliabilityInputs,
                             total_units: int | None = None) -> list[int]:
    """Units in a scheduled refueling outage per project month.

    Legacy rule: a commissioned unit runs while
    MOD(month - start, cycle) < cycle - duration, i.e. it refuels in the final
    `refueling_duration_months` of every cycle.
    """
    cycle = inp.refueling_cycle_months
    duration = inp.refueling_duration_months
    if duration == 0:
        return [0] * inp.num_months()
    starts = unit_start_months(inp, total_units)
    return [
        sum(1 for s in starts
            if month >= s and ((month - s) % cycle) >= cycle - duration)
        for month in range(inp.num_months())
    ]


def active_units_after_refueling_by_month(
        inp: ReliabilityInputs, total_units: int | None = None) -> list[int]:
    """Operating-capable units per month = commissioned - refueling."""
    commissioned = active_units_by_month(inp, total_units)
    refueling = refueling_units_by_month(inp, total_units)
    return [max(0, c - r) for c, r in zip(commissioned, refueling)]


# ===================================================================== #
# Monthly profiles
# ===================================================================== #
def monthly_availability(inp: ReliabilityInputs,
                         total_units: int | None = None) -> list[float]:
    """Per-month assessed reliability for the active role's model.

    Scheduled refueling is removed from the fleet BEFORE the forced-outage
    binomial is applied.

    Two deliberate differences from the first Python port:
      * refueling is modeled explicitly rather than folded into the forced-
        outage rate, so Primary monthly results change;
      * months before nuclear commissioning are assessed on grid + diesel
        availability instead of being hard-coded to 0.0, so a site whose backup
        alone covers the load reports a non-zero pre-commissioning reliability.
    """
    return [reliability_for_active(inp, active)
            for active in active_units_after_refueling_by_month(inp, total_units)]


def monthly_availability_secondary(inp: ReliabilityInputs,
                                   total_units: int | None = None) -> list[float]:
    """System-wide monthly reliability for a Secondary supply configuration."""
    return [system_reliability_secondary(inp, active)
            for active in active_units_after_refueling_by_month(inp, total_units)]


def worst_month_details(inp: ReliabilityInputs,
                        total_units: int | None = None) -> tuple[int, int, float]:
    """(1-based month, operating-capable units that month, reliability).

    Single implementation of the profile scan; worst_month() delegates here.
    """
    active_profile = active_units_after_refueling_by_month(inp, total_units)
    reliability_profile = [reliability_for_active(inp, active)
                           for active in active_profile]
    if not reliability_profile:
        return (0, 0, 1.0)
    index = min(range(len(reliability_profile)),
                key=reliability_profile.__getitem__)
    return (index + 1, active_profile[index], reliability_profile[index])


def worst_month(inp: ReliabilityInputs,
                total_units: int | None = None) -> tuple[int, float]:
    """(1-based month, reliability) of the worst month over the horizon."""
    month, _active, reliability = worst_month_details(inp, total_units)
    return (month, reliability)


# ===================================================================== #
# Fleet scenarios and recommendation
# ===================================================================== #
@dataclass(frozen=True)
class FleetScenario:
    """Candidate nuclear fleet assessed using one recommendation basis.

    For ``all_online``, ``legacy_mature``, and ``strict_refueling``,
    ``active_units`` is the mature-fleet active count. For ``worst_month``, it is
    the active-unit count during the least-reliable month.
    """
    reserve_units: int
    total_units: int
    active_units: int
    reliability: float
    basis: RecommendationBasis

    def meets_target(self, target: float) -> bool:
        return self.reliability >= target


def scenario_total_units(inp: ReliabilityInputs, reserve_units: int) -> int:
    """Legacy Table rule: Total Units = MAX(base + reserves, starting batch).

    Because of the MAX, small reserve values can collapse to the same fleet
    when starting_nuclear_batch dominates; that mirrors the workbook.
    """
    if reserve_units < 0:
        raise ValueError("reserve_units must be non-negative")
    return max(base_units_needed(inp) + reserve_units, inp.starting_nuclear_batch)


def scenario_active_units(inp: ReliabilityInputs, total_units: int,
                          basis: RecommendationBasis = "legacy_mature") -> int:
    """Active units for a mature-fleet basis (see RecommendationBasis)."""
    _validate_basis(basis)
    if total_units < 0:
        raise ValueError("total_units must be non-negative")
    if basis == "worst_month":
        raise ValueError("scenario_active_units does not apply to 'worst_month'; "
                         "use worst_month_details() instead")
    if basis == "all_online":
        offline = 0
    elif basis == "legacy_mature":
        # Legacy column C is '=$B$7' -- months used as a unit count, on purpose.
        offline = inp.refueling_duration_months
    else:  # strict_refueling
        offline = math.ceil(
            total_units * inp.refueling_duration_months / inp.refueling_cycle_months)
    return max(0, total_units - offline)


def scenario_assessment(inp: ReliabilityInputs, total_units: int,
                        basis: RecommendationBasis = "legacy_mature",
                        ) -> tuple[int, float]:
    """(active units, reliability) for an explicit fleet under `basis`."""
    _validate_basis(basis)
    if total_units < 0:
        raise ValueError("total_units must be non-negative")
    if basis == "worst_month":
        _month, active, reliability = worst_month_details(inp, total_units)
        return (active, reliability)
    active = scenario_active_units(inp, total_units, basis)
    return (active, reliability_for_active(inp, active))


def scenario_reliability(inp: ReliabilityInputs, total_units: int,
                         basis: RecommendationBasis = "legacy_mature") -> float:
    """Assessed reliability of an explicit fleet under the given basis."""
    _active, reliability = scenario_assessment(inp, total_units, basis)
    return reliability


def scenario_for_reserve(inp: ReliabilityInputs, reserve_units: int,
                         basis: RecommendationBasis = "legacy_mature",
                         ) -> FleetScenario:
    """Evaluate one reserve scenario using the selected assessment basis."""
    total = scenario_total_units(inp, reserve_units)
    active, reliability = scenario_assessment(inp, total, basis)
    return FleetScenario(reserve_units=reserve_units, total_units=total,
                         active_units=active, reliability=reliability, basis=basis)


def fleet_scenarios(inp: ReliabilityInputs, max_reserves: int = 5,
                    basis: RecommendationBasis = "legacy_mature",
                    ) -> list[FleetScenario]:
    """Evaluate base+0 .. base+max_reserves candidate fleets."""
    _validate_basis(basis)
    if max_reserves < 0:
        raise ValueError("max_reserves must be non-negative")
    return [scenario_for_reserve(inp, reserve, basis)
            for reserve in range(max_reserves + 1)]


def recommended_configuration(inp: ReliabilityInputs, max_reserves: int = 5,
                              basis: RecommendationBasis = "legacy_mature",
                              ) -> FleetScenario | None:
    """Smallest fleet meeting target_reliability, or None if none does."""
    for scenario in fleet_scenarios(inp, max_reserves, basis):
        if scenario.meets_target(inp.target_reliability):
            return scenario
    return None
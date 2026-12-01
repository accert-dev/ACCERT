"""Overnight capital cost, learning curve, multi-unit bulk savings, construction
finance factor (CFF), and total capital investment.

Reference: APEX Technical Documentation,
§3.1 Dollar Year, §3.2 Overnight Capital Cost (BOAK), §3.3 Learning Rate,
§3.4 Multi-Unit Cost Reduction, §3.6 Construction Finance Factor,
§3.7 Total Capital Investment.

Validated against the APEX reference value (1000 MWe, 1 unit, USD2025, cd=5):
    OCC 1st unit = 18562 * 1000^-0.16 * 1.1 = 6761 $/kWe
    learning rate = 0.145 * 1000^-0.083 = 8.17%
    CFF(cd=5)     = 1.1420
    TCI all-at-once = (6761*1 + 110) * 1.1420 = 7847 $/kWe
"""

from __future__ import annotations

from apex.io.inputs import ScenarioInput
from apex.core.constants import LR_A, LR_B, USD2025_MULTIPLIER, OCC_BATCH_LEARNING_EXP


def dollar_multiplier(dollar_year: str) -> float:
    """USD2022 -> 1.0; USD2025 -> 1.1 (cost-vintage escalation)."""
    return USD2025_MULTIPLIER if dollar_year == "USD2025" else 1.0


def occ_boak(inp: ScenarioInput) -> float:
    """Return BOAK first-unit OCC in $/kWe.

    An enabled external OCC override is interpreted as a USD2025
    first-unit/BOAK base value and is not re-escalated. Learning and
    multi-unit savings remain active when later-unit costs are derived.
    """
    enabled, value = inp.overrides.occ
    mult = dollar_multiplier(inp.dollar_year)
    if enabled:
        # External OCC is a USD2025 first-unit/BOAK value and is not re-escalated.
        return value
    p = inp.technical.unit_capacity_mwe
    if inp.occ_assumption == "Conservative":
        base = 25110 * p ** -0.175
    else:
        base = 18562 * p ** -0.16
    return base * mult


def learning_rate(unit_capacity_mwe: float) -> float:
    """Learning rate LR = 0.145 * P^-0.083."""
    return LR_A * unit_capacity_mwe ** LR_B


def m_all_factor(n_units: int, apply_saving: bool) -> float:
    """Return the fleet-average multi-unit bulk-saving factor."""
    if not apply_saving:
        return 1.0

    return (
        sum(
            (u ** OCC_BATCH_LEARNING_EXP) / u
            for u in range(1, n_units + 1)
        )
        / n_units
    )

def _validate_construction_years(construction_years: int) -> int:
    """Require an integer construction duration from 0 through 10."""
    if (
        not isinstance(construction_years, int)
        or isinstance(construction_years, bool)
        or construction_years not in _CFF_WEIGHTS
    ):
        raise ValueError(
            "construction_years must be an integer from 0 to 10; "
            f"got {construction_years!r}"
        )

    return construction_years

# Construction Finance Factor weight tables, indexed by construction duration
# (years). Each list is the per-construction-year disbursement weights.
_CFF_WEIGHTS: dict[int, list[float]] = {
    0: [],
    1: [1.0],
    2: [0.4, 0.6],
    3: [0.2, 0.5, 0.3],
    4: [0.1786062, 0.4082179, 0.3461886, 0.0669873],
    #Note: the cd=4 weights are unrounded. The previously rounded set 
    #[0.18, 0.41, 0.35, 0.07] summed to 1.01, overstating capital by 1%.
    5: [0.103459, 0.267309, 0.319984, 0.241629, 0.067620],
    6: [0.07, 0.18, 0.26, 0.25, 0.18, 0.06],
    7: [0.05, 0.14, 0.21, 0.22, 0.20, 0.14, 0.04],
    8: [0.04, 0.11, 0.17, 0.19, 0.19, 0.15, 0.10, 0.05],
    9: [0.03, 0.08, 0.13, 0.16, 0.17, 0.16, 0.13, 0.09, 0.05],
    10: [0.02, 0.06, 0.10, 0.14, 0.14, 0.15, 0.14, 0.12, 0.08, 0.05],
}


def cff_weights(construction_years: int) -> tuple[float, ...]:
    """Return construction-period disbursement weights."""
    cd = _validate_construction_years(construction_years)
    return tuple(_CFF_WEIGHTS[cd])


def cff(
    construction_years: int,
    wacc_con_nominal: float,
    tax_rate: float,
) -> float:
    """Return the NREL construction finance factor."""
    cd = _validate_construction_years(construction_years)

    if cd == 0:
        return 1.0

    weights = _CFF_WEIGHTS[cd]

    def a(y: int) -> float:
        return 1 + (1 - tax_rate) * (
            (1 + wacc_con_nominal) ** (cd - y - 0.5) - 1
        )

    return sum(weight * a(y) for y, weight in enumerate(weights))

def even_cff_weights(
    construction_years: int,
) -> tuple[float, ...]:
    """Return even construction-spending weights for Uprate."""
    cd = _validate_construction_years(construction_years)

    if cd == 0:
        return ()

    return (1.0 / cd,) * cd


def even_cff(
    construction_years: int,
    wacc_con_nominal: float,
    tax_rate: float,
) -> float:
    """Return the construction finance factor under even spending."""
    cd = _validate_construction_years(construction_years)

    if cd == 0:
        return 1.0

    def accumulated_interest(year: int) -> float:
        return 1 + (1 - tax_rate) * (
            (1 + wacc_con_nominal) ** (cd - year - 0.5) - 1
        )

    return sum(
        (1.0 / cd) * accumulated_interest(year)
        for year in range(cd)
    )

def gcc_per_kwe(inp: ScenarioInput) -> float:
    """Grid connection cost ($/kWe) = base * dollar multiplier. Honors EXT override."""
    enabled, value = inp.overrides.gcc
    if enabled:
        return value
    return inp.gcc_dollar_per_kwe * dollar_multiplier(inp.dollar_year)


def tci_all_at_once_per_kwe(occ_1st: float, m_all: float, gcc: float, cff_value: float) -> float:
    """Total Capital Investment ($/kWe), all-at-once basis:
    (OCC_1st * m_all + GCC) * CFF."""
    return (occ_1st * m_all + gcc) * cff_value

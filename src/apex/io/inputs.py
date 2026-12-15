"""APEX input contract: the stable, versioned surface that callers (a user
script, the coupling agent, or ACCERT) fill in to describe a scenario.

Field-to-section map in the APEX Technical Documentation: technical/CF §5.1,
financial §2.1, tax credits §2.7, dollar year §3.1, residual value §7,
pricing (grid price, Mankala) §6.

The dataclasses are frozen so a scenario cannot change during a calculation.
Treat the fields as a public API: add optional fields freely, but do not rename
or remove existing ones without bumping the major version in apex/version.py.

Every field notes its corresponding cell in the APEX Excel model (e.g. "B3") so
you can trace each Python field back to the spreadsheet it replaces.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from apex._validation import require_finite_number

UPRATE_STRATEGIES = ("1U", "2U", "3U", "All")
PHASING_STRATEGIES = ("All at once", "Two-phase", "Three-phase", "One by one")
OCC_ASSUMPTIONS = ("Moderate", "Conservative")
OM_PROJECTIONS = ("Moderate", "Conservative", "Advanced")
CREDIT_TYPES = ("None", "ITC", "PTC")
PTC_SECTIONS = ("45U", "45Y", "48E")
MACRS_SCHEDULES = ("auto", "15-year", "5-year")

_UPRATE_STRATEGY_ALIASES = {
    "1u": "1U",
    "1 unit": "1U",
    "2u": "2U",
    "2 units": "2U",
    "3u": "3U",
    "3 units": "3U",
    "all": "All",
    "all units": "All",
}

_UPRATE_FOM_CHANGE_MAP = {
    "Unchanged": 1.0,
    "+3%": 1.03,
    "3%": 1.03,
    "+5%": 1.05,
    "5%": 1.05,
    "+10%": 1.10,
    "10%": 1.10,
    "-3%": 0.97,
    "-5%": 0.95,
    "-10%": 0.90,
}

_UPRATE_FUEL_CHANGE_MAP = {
    "Unchanged": 1.0,
    "+3%": 1.03,
    "3%": 1.03,
    "+5%": 1.05,
    "5%": 1.05,
    "+7%": 1.07,
    "7%": 1.07,
    "+10%": 1.10,
    "10%": 1.10,
}


def normalize_uprate_strategy(strategy: str) -> str:
    """Normalize an Uprate strategy alias to 1U, 2U, 3U, or All."""
    normalized = _UPRATE_STRATEGY_ALIASES.get(strategy.strip().lower())
    if normalized is None:
        raise ValueError(
            f"uprate strategy must be one of {UPRATE_STRATEGIES}; "
            f"got {strategy!r}"
        )
    return normalized


@dataclass(frozen=True)
class TechnicalInputs:
    """Reactor + plant technical specification (Excel 'PPA Calculator' rows)."""
    unit_capacity_mwe: float = 1000.0     # B3  per-unit electrical capacity
    n_units: int = 1                      # B4  number of units in the fleet
    refuel_cycle_months: int = 18         # B6  months between refuelings
    refuel_outage_months: int = 1         # B7  outage length per refueling
    unplanned_outage_frac: float = 0.02   # B8  unplanned unavailability (2%)
    project_life_yr: int = 60             # B11 economic project lifetime
    ppa_duration_yr: int = 30             # B12 PPA contract term

    def __post_init__(self) -> None:
        for name in (
            "unit_capacity_mwe",
            "refuel_cycle_months",
            "refuel_outage_months",
            "unplanned_outage_frac",
            "project_life_yr",
            "ppa_duration_yr",
        ):
            require_finite_number(name, getattr(self, name))

        if self.unit_capacity_mwe <= 0:
            raise ValueError("unit_capacity_mwe must be > 0")

        if (
            not isinstance(self.n_units, int)
            or isinstance(self.n_units, bool)
            or self.n_units < 1
        ):
            raise ValueError("n_units must be an integer >= 1")

        if self.refuel_cycle_months <= 0:
            raise ValueError("refuel_cycle_months must be > 0")

        if self.refuel_outage_months < 0:
            raise ValueError("refuel_outage_months must be >= 0")

        if not 0 <= self.unplanned_outage_frac < 1:
            raise ValueError("unplanned_outage_frac must be in [0, 1)")

        if self.project_life_yr <= 0:
            raise ValueError("project_life_yr must be > 0")

        if not 0 < self.ppa_duration_yr <= self.project_life_yr:
            raise ValueError(
                "ppa_duration_yr must be > 0 and <= project_life_yr"
            )

@dataclass(frozen=True)
class UprateInputs:
    """Uprate-specific parameters."""

    reactor_type: Literal["PWR", "BWR"] = "PWR"
    occ_source: Literal["Default", "INL 2025"] = "Default"
    report_strategy: str = "1U"
    fom_change: str = "Unchanged"
    fuel_change: str = "Unchanged"
    learning_rate: float = 0.0

    def __post_init__(self) -> None:
        require_finite_number("learning_rate", self.learning_rate)

        if self.reactor_type not in {"PWR", "BWR"}:
            raise ValueError(
                "reactor_type must be 'PWR' or 'BWR'; "
                f"got {self.reactor_type!r}"
            )

        if self.occ_source not in {"Default", "INL 2025"}:
            raise ValueError(
                "occ_source must be 'Default' or 'INL 2025'; "
                f"got {self.occ_source!r}"
            )

        object.__setattr__(
            self,
            "report_strategy",
            normalize_uprate_strategy(self.report_strategy),
        )

        if self.fom_change not in _UPRATE_FOM_CHANGE_MAP:
            raise ValueError(
                f"unsupported fom_change {self.fom_change!r}"
            )

        if self.fuel_change not in _UPRATE_FUEL_CHANGE_MAP:
            raise ValueError(
                f"unsupported fuel_change {self.fuel_change!r}"
            )

        if not 0.0 <= self.learning_rate < 1.0:
            raise ValueError("learning_rate must be in [0, 1)")

    @property
    def fom_multiplier(self) -> float:
        """Resolved fixed-O&M multiplier."""
        return _UPRATE_FOM_CHANGE_MAP[self.fom_change]

    @property
    def fuel_multiplier(self) -> float:
        """Resolved fuel-cost multiplier."""
        return _UPRATE_FUEL_CHANGE_MAP[self.fuel_change]

@dataclass(frozen=True)
class FinancialInputs:
    """NREL-methodology financing parameters."""
    debt_share: float = 0.80              # B17
    equity_share: float = 0.20            # B18
    r_debt: float = 0.075                 # B19 nominal cost of debt
    r_equity: float = 0.10                # B20 nominal cost of equity
    equity_premium: float = 0.02          # B21 equity premium during construction
    tax_rate: float = 0.257               # B22 blended corporate tax rate
    inflation: float = 0.025              # B23 nominal inflation
    
    def __post_init__(self) -> None:
        for name in (
            "debt_share",
            "equity_share",
            "r_debt",
            "r_equity",
            "equity_premium",
            "tax_rate",
            "inflation",
        ):
            value = getattr(self, name)
            require_finite_number(name, value)
            if value < 0:
                raise ValueError(
                    f"{name} must be non-negative; got {value!r}"
                )

        total_share = self.debt_share + self.equity_share
        if abs(total_share - 1.0) > 1.0e-9:
            raise ValueError(
                "debt_share and equity_share must sum to 1.0; "
                f"got {total_share}"
            )

        if self.tax_rate >= 1.0:
            raise ValueError("tax_rate must be less than 1.0")

@dataclass(frozen=True)
class TaxCreditInputs:
    """IRA/NREL tax-credit selection."""
    credit_type: Literal["None", "ITC", "PTC"] = "None"     # B38
    itc_pct: float = 0.30                                    # B39 effective ITC rate
    ptc_section: Literal["45U", "45Y", "48E"] = "45U"        # B41
    ptc_dollar_per_mwh: float = 30.0                         # B42 statutory PTC ($/MWh)

    # MACRS schedule control. "auto" applies the IRA rule (ITC->48E->5-yr;
    # 45U PTC->15-yr; 45Y PTC->5-yr). Set "15-year" or "5-year" to force the
    # schedule manually (e.g. to reproduce a workbook that applied 15-yr to ITC).
    macrs_schedule: Literal["auto", "15-year", "5-year"] = "auto"

    def __post_init__(self) -> None:
        require_finite_number("itc_pct", self.itc_pct)
        require_finite_number("ptc_dollar_per_mwh", self.ptc_dollar_per_mwh)

        if self.credit_type not in CREDIT_TYPES:
            raise ValueError(
                f"credit_type must be one of {CREDIT_TYPES}; got {self.credit_type!r}"
            )

        if not 0 <= self.itc_pct <= 1:
            raise ValueError(f"itc_pct must be in [0, 1]; got {self.itc_pct!r}")

        if self.ptc_section not in PTC_SECTIONS:
            raise ValueError(
                f"ptc_section must be one of {PTC_SECTIONS}; got {self.ptc_section!r}"
            )

        if self.ptc_dollar_per_mwh < 0:
            raise ValueError(
                f"ptc_dollar_per_mwh must be >= 0; got {self.ptc_dollar_per_mwh!r}"
            )

        if self.macrs_schedule not in MACRS_SCHEDULES:
            raise ValueError(
                f"macrs_schedule must be one of {MACRS_SCHEDULES}; "
                f"got {self.macrs_schedule!r}"
            )


@dataclass(frozen=True)
class StorageInputs:
    """Optional BESS (battery) price-adder inputs. OFF by default: when
    `enabled` is False every mode adder is 0.0 and APEX is unchanged.

    NPP/plant quantities (capacity, CF, generation, contracted/DC energy, WACC,
    horizons, ownership share) are taken from the resolved scenario - only the
    storage-specific fields below are new. Costs are USD2022 and are escalated
    x1.10 automatically when the scenario dollar_year is "USD2025".
    """
    enabled: bool = False
    # Battery power sized as a fraction of TOTAL INSTALLED NPP capacity
    # (unit_capacity_mwe * n_units). e.g. 0.20 = 1200 MW on a 6000 MW fleet.
    # Default 0.20 matches the Excel interface (BESS_POWER_FRAC), so enabling
    # storage gives the same adder in the numeric engine and the workbook.
    bess_power_frac_of_peak: float = 0.20
    bess_duration_hr: float = 4.0

    # Cost basis (USD2022; auto x1.10 for USD2025)
    energy_cost_per_kwh: float = 391.0           # $/kWh usable energy
    power_cost_per_kw: float = 363.0             # $/kW power
    grid_connection_cost_per_kwe: float = 100.0  # $/kW interconnection
    fom_fraction_of_overnight_capex: float = 0.025

    # Battery economics / finance
    battery_life_years: int = 15                 # replacement vintage interval
    bess_itc_rate: float = 0.30                  # ITC only; no PTC for storage
    construction_years: int = 1                  # NREL: 1-yr storage build
    construction_spend_fractions: tuple[float, ...] = (1.0,)  # 100% spend in year 0

    def __post_init__(self) -> None:
        # A JSON string such as "false" is truthy, so accept real booleans only.
        if not isinstance(self.enabled, bool):
            raise ValueError(
                f"enabled must be true or false; got {self.enabled!r}"
            )

        for name in (
            "bess_power_frac_of_peak",
            "bess_duration_hr",
            "energy_cost_per_kwh",
            "power_cost_per_kw",
            "grid_connection_cost_per_kwe",
            "fom_fraction_of_overnight_capex",
            "bess_itc_rate",
        ):
            require_finite_number(name, getattr(self, name))

        for name in (
            "bess_power_frac_of_peak",
            "energy_cost_per_kwh",
            "power_cost_per_kw",
            "grid_connection_cost_per_kwe",
            "fom_fraction_of_overnight_capex",
        ):
            value = getattr(self, name)
            if value < 0:
                raise ValueError(
                    f"{name} must be non-negative; got {value!r}"
                )

        if self.bess_duration_hr <= 0:
            raise ValueError(
                f"bess_duration_hr must be > 0; got {self.bess_duration_hr!r}"
            )

        if not 0 <= self.bess_itc_rate <= 1:
            raise ValueError(
                f"bess_itc_rate must be in [0, 1]; got {self.bess_itc_rate!r}"
            )

        for name in ("battery_life_years", "construction_years"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(
                    f"{name} must be an integer >= 1; got {value!r}"
                )

        fractions = tuple(self.construction_spend_fractions)
        for fraction in fractions:
            require_finite_number("construction_spend_fractions", fraction)
        if len(fractions) != self.construction_years:
            raise ValueError(
                "construction_spend_fractions needs one fraction per "
                f"construction year ({self.construction_years}); "
                f"got {len(fractions)}"
            )
        if any(f < 0 for f in fractions):
            raise ValueError(
                "construction_spend_fractions must be non-negative"
            )
        if abs(sum(fractions) - 1.0) > 1.0e-9:
            raise ValueError(
                "construction_spend_fractions must sum to 1.0; "
                f"got {sum(fractions)}"
            )


@dataclass(frozen=True)
class ExternalOverrides:
    """ACCERT and external-coupling cost overrides.

    Each cost entry is an ``(enabled, value)`` pair. When an override is
    enabled, APEX uses its value instead of the corresponding internal cost
    estimate.

    An enabled OCC override is interpreted as the USD2025 first-unit/BOAK
    cost. It is not re-escalated by the dollar-year multiplier. Configured
    batch learning and multi-unit savings remain active when deriving later
    unit costs.

    An enabled FOM override directly replaces fixed O&M in $/kWe-yr,
    including an explicit zero value. Displayed total O&M can be
    reverse-calculated from the external FOM and resolved VOM. Fuel is not
    included in that reverse calculation.

    ``contingency_pct`` is reserved for future coupling and is informational
    in this release; it is not applied to capital cost or pricing.
    """
    occ: tuple[bool, float] = (False, 0.0)             # $/kWe  overnight capital cost
    # USD2025 $/kWe first-unit/BOAK OCC.
    # Learning and multi-unit savings remain active.
    fom: tuple[bool, float] = (False, 0.0)             # $/kW-yr fixed O&M
    vom: tuple[bool, float] = (False, 0.0)             # $/MWh  variable O&M
    fuel: tuple[bool, float] = (False, 0.0)            # $/MWh  fuel
    gcc: tuple[bool, float] = (False, 0.0)             # $/kWe  grid connection
    contingency_pct: tuple[bool, float] = (False, 0.0)
    source_label: str = "ACCERT"                       # provenance tag (EXT_SOURCE)

    def __post_init__(self) -> None:
        for name in ("occ", "fom", "vom", "fuel", "gcc", "contingency_pct"):
            pair = getattr(self, name)
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or not isinstance(pair[0], bool)
                or isinstance(pair[1], bool)
                or not isinstance(pair[1], (int, float))
            ):
                raise ValueError(
                    f"{name} must be an (enabled, value) pair such as "
                    f"(True, 6200.0); got {pair!r}"
                )
            if not math.isfinite(pair[1]) or pair[1] < 0:
                raise ValueError(
                    f"{name} value must be a finite number >= 0; got {pair[1]!r}"
                )

        if not isinstance(self.source_label, str):
            raise ValueError("source_label must be a string")


@dataclass(frozen=True)
class ScenarioInput:
    """Top-level scenario. Every field has a default, so only values that differ
    from the 1000 MWe greenfield base case need to be set."""
    technical: TechnicalInputs = field(default_factory=TechnicalInputs)
    financial: FinancialInputs = field(default_factory=FinancialInputs)
    tax: TaxCreditInputs = field(default_factory=TaxCreditInputs)
    uprate: UprateInputs = field(default_factory=UprateInputs)

    # Data-center peak load. This is primarily a user input. If omitted (None) it
    # auto-resolves to total installed reactor capacity (unit_capacity_mwe *
    # n_units); set a value to size the data center, normally at or below total
    # capacity (e.g. 1000 for one 1000 MWe unit).
    dc_peak_load_mwe: float | None = None
    cop: float = 5.2                      # cooling coefficient of performance

    # Cost vintage & site
    dollar_year: Literal["USD2022", "USD2025"] = "USD2025"   # 1.1x escalation if 2025
    gcc_dollar_per_kwe: float = 100.0     # base grid-connection cost (USD2022 base)

    # Construction & phasing (drive CFF and multi-unit OCC)
    construction_duration_years: int = 7  # years per unit (greenfield default)
    phasing_strategy: Literal["All at once", "Two-phase", "Three-phase",
                              "One by one"] = "All at once"
    phasing_interval_months: int = 12
    apply_multi_unit_saving: bool = True

    # Cost-assumption selectors
    occ_assumption: Literal["Moderate", "Conservative"] = "Moderate"
    om_projection: Literal["Moderate", "Conservative", "Advanced"] = "Moderate"

    # Set an explicit fraction (e.g. 0.50) to override. Leaving this as None
    # preserves the spreadsheet's automatic behavior; an explicit 0.0 disables
    # the automatic residual-value rule.
    residual_value_pct: float | None = None

    # Contracted power per unit (MWe) for Mode 2/3 PPA sizing. None -> auto:
    # the data-center peak load is split evenly across units, so the total
    # contracted capacity equals dc_peak_load_mwe. Set a value to override the
    # per-unit contracted power (total contracted = value * n_units).
    contracted_power_per_unit_mwe: float | None = None

    # Grid export price for Shared-Risk mode
    grid_price_per_mwh: float = 35.0

    # Mankala-mode parameters (only used by Mode 4)
    dc_cost_of_capital_real: float = 0.0
    dc_ownership_share: float = 0.4

    # External coupling
    overrides: ExternalOverrides = field(default_factory=ExternalOverrides)

    # Optional BESS storage price adder (disabled by default -> APEX unchanged)
    storage: StorageInputs = field(default_factory=StorageInputs)
    
    def __post_init__(self) -> None:
        for name in (
            "dc_peak_load_mwe",
            "cop",
            "gcc_dollar_per_kwe",
            "phasing_interval_months",
            "residual_value_pct",
            "contracted_power_per_unit_mwe",
            "grid_price_per_mwh",
            "dc_cost_of_capital_real",
            "dc_ownership_share",
        ):
            value = getattr(self, name)
            if value is not None:
                require_finite_number(name, value)

        if self.dollar_year not in {"USD2022", "USD2025"}:
            raise ValueError(
                "dollar_year must be USD2022 or USD2025"
            )

        for name, allowed in (
            ("phasing_strategy", PHASING_STRATEGIES),
            ("occ_assumption", OCC_ASSUMPTIONS),
            ("om_projection", OM_PROJECTIONS),
        ):
            value = getattr(self, name)
            if value not in allowed:
                raise ValueError(f"{name} must be one of {allowed}; got {value!r}")

        if (
            not isinstance(self.construction_duration_years, int)
            or isinstance(self.construction_duration_years, bool)
            or not 0 <= self.construction_duration_years <= 10
        ):
            raise ValueError(
                "construction_duration_years must be an integer from 0 to 10"
            )

        if self.phasing_interval_months < 0:
            raise ValueError(
                "phasing_interval_months must be non-negative"
            )

        if self.residual_value_pct is not None and not (
            0 <= self.residual_value_pct <= 1
        ):
            raise ValueError(
                "residual_value_pct must be in [0, 1]"
            )

        if not 0 <= self.dc_ownership_share <= 1:
            raise ValueError(
                "dc_ownership_share must be in [0, 1]"
            )

        if self.resolved_dc_peak_load_mwe() <= 0:
            raise ValueError("dc_peak_load_mwe must be > 0")

        if self.resolved_contracted_total_mwe() <= 0:
            raise ValueError("contracted capacity must be > 0")
        
    @classmethod
    def greenfield_defaults(cls) -> "ScenarioInput":
        """Return canonical formula-workbook Greenfield defaults."""
        return cls(
            technical=TechnicalInputs(
                unit_capacity_mwe=1000.0,
                n_units=6,
                refuel_cycle_months=18,
                refuel_outage_months=1,
                unplanned_outage_frac=0.02,
                project_life_yr=60,
                ppa_duration_yr=30,
            ),
            tax=TaxCreditInputs(
                credit_type="ITC",
                itc_pct=0.30,
                ptc_section="45U",
                ptc_dollar_per_mwh=30.0,
                macrs_schedule="auto",
            ),
            dc_peak_load_mwe=6000.0,
            dollar_year="USD2025",
            gcc_dollar_per_kwe=100.0,
            construction_duration_years=7,
            phasing_strategy="One by one",
            phasing_interval_months=12,
            apply_multi_unit_saving=True,
            occ_assumption="Moderate",
            om_projection="Moderate",
            residual_value_pct=None,
        )

    @classmethod
    def c2n_defaults(cls) -> "ScenarioInput":
        """Return canonical formula-workbook C2N defaults."""
        return cls(
            technical=TechnicalInputs(
                unit_capacity_mwe=330.0,
                n_units=3,
                refuel_cycle_months=18,
                refuel_outage_months=1,
                unplanned_outage_frac=0.0,
                project_life_yr=60,
                ppa_duration_yr=30,
            ),
            tax=TaxCreditInputs(
                credit_type="ITC",
                itc_pct=0.40,
                ptc_section="45U",
                ptc_dollar_per_mwh=30.0,
                macrs_schedule="auto",
            ),
            dc_peak_load_mwe=1000.0,
            dollar_year="USD2025",
            gcc_dollar_per_kwe=0.0,
            construction_duration_years=5,
            phasing_strategy="One by one",
            phasing_interval_months=12,
            apply_multi_unit_saving=True,
            occ_assumption="Moderate",
            om_projection="Moderate",
            residual_value_pct=None,
        )
    @classmethod
    def uprate_defaults(cls) -> "ScenarioInput":
        """Return canonical formula-workbook Uprate defaults."""
        return cls(
            technical=TechnicalInputs(
                unit_capacity_mwe=1000.0,
                n_units=3,
                refuel_cycle_months=18,
                refuel_outage_months=1,
                unplanned_outage_frac=0.02,
                project_life_yr=60,
                ppa_duration_yr=30,
            ),
            tax=TaxCreditInputs(
                credit_type="ITC",
                itc_pct=0.30,
                ptc_section="45U",
                ptc_dollar_per_mwh=30.0,
                macrs_schedule="auto",
            ),
            uprate=UprateInputs(),
            dc_peak_load_mwe=100.0,
            dollar_year="USD2025",
            gcc_dollar_per_kwe=100.0,
            construction_duration_years=5,
            phasing_strategy="One by one",
            phasing_interval_months=12,
            apply_multi_unit_saving=False,
            occ_assumption="Moderate",
            om_projection="Moderate",
            residual_value_pct=0.0,
        )
    
    def resolved_residual_value_pct(self) -> float:
        """Apply the APEX auto-rule when residual_value_pct is None.
        0.66 for a 20-year PPA term, otherwise 0.50."""
        if self.residual_value_pct is not None:
            return self.residual_value_pct
        return 0.66 if self.technical.ppa_duration_yr == 20 else 0.50

    def resolved_dc_peak_load_mwe(self) -> float:
        """Data-center peak load. Auto (None) equals total installed reactor
        capacity (unit_capacity_mwe * n_units); otherwise the set value."""
        if self.dc_peak_load_mwe is not None:
            return self.dc_peak_load_mwe
        return self.technical.unit_capacity_mwe * self.technical.n_units

    def resolved_contracted_total_mwe(self) -> float:
        """Total contracted capacity for Mode 2/3. Auto (None) equals the resolved
        data-center peak load; otherwise per-unit value * n_units."""
        if self.contracted_power_per_unit_mwe is None:
            return self.resolved_dc_peak_load_mwe()
        return self.contracted_power_per_unit_mwe * self.technical.n_units

"""Reliability input contract.

Primary nuclear is sized for full facility demand, with grid and diesel
treated as contingency sources. Secondary nuclear is sized for the nominal
capacity gap after grid and diesel, while system reliability is evaluated
against complete facility demand.

For the Secondary model, system failure occurs when available nuclear, grid,
and diesel capacity is less than facility demand. See
``apex.reliability.calculator.p_system_failure_secondary``.

The deprecated role names ``Backup`` and ``Peaking`` are normalized to
``Secondary`` and emit a ``DeprecationWarning``.
"""

from __future__ import annotations

import json
import math
import warnings
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Mapping

from apex._validation import require_finite_number

PRIMARY = "Primary"
SECONDARY = "Secondary"

#: Canonical roles (what the workbook and the CLI advertise).
ROLES: tuple[str, ...] = (PRIMARY, SECONDARY)

#: Accepted spellings -> canonical role (lookup key is lower-cased).
ROLE_ALIASES: dict[str, str] = {
    "primary": PRIMARY,
    "secondary": SECONDARY,
    "backup": SECONDARY,   # deprecated APEX-port vocabulary
    "peaking": SECONDARY,  # deprecated APEX-port vocabulary
}

#: Aliases that emit a DeprecationWarning when used.
DEPRECATED_ALIASES: frozenset[str] = frozenset({"backup", "peaking"})


def normalize_role(role: str) -> str:
    """Map any accepted spelling of a nuclear role to its canonical name."""
    key = str(role).strip().lower()
    if key in DEPRECATED_ALIASES:
        warnings.warn(
            f"nuclear_role={role!r} is deprecated; use 'Secondary'.",
            DeprecationWarning,
            stacklevel=2,
        )
    try:
        return ROLE_ALIASES[key]
    except KeyError:
        raise ValueError(
            f"Unknown nuclear_role {role!r}; expected one of {list(ROLES)} "
            f"(accepted spellings: {sorted(ROLE_ALIASES)})"
        ) from None


@dataclass(frozen=True)
class ReliabilityInputs:
    # --- Reliability targets ---
    target_reliability: float = 0.99995
    grid_reliability: float = 0.999985

    # --- Demand & nuclear fleet ---
    peak_demand_mw: float = 1000.0
    reactor_size_mw: float = 100.0
    refueling_cycle_months: int = 18
    refueling_duration_months: int = 1
    nuc_forced_outage_rate: float = 0.02

    # --- Backup supply ---
    grid_import_capacity_mw: float = 300.0
    diesel_total_capacity_mw: float = 100.0
    #: Standby duty: P(diesel fails to start on demand).  Used by PRIMARY.
    diesel_fail_to_start: float = 0.01
    #: Continuous duty: P(diesel capacity unavailable this month).  Used by
    #: SECONDARY when supplied; otherwise diesel_fail_to_start is reused.
    diesel_forced_outage_rate: float | None = None

    # --- Project timeline & commissioning ---
    project_duration_years: int = 20
    commissioning_interval_months: int = 1
    first_nuclear_start_year: int = 1
    starting_nuclear_batch: int = 1

    # --- Role of nuclear in the supply stack ---
    nuclear_role: str = PRIMARY  # "Primary" | "Secondary"

    # ------------------------------------------------------------------ #
    # normalization + validation (frozen -> object.__setattr__)
    # ------------------------------------------------------------------ #
    def __post_init__(self) -> None:
        object.__setattr__(self, "nuclear_role", normalize_role(self.nuclear_role))

        for field in fields(self):
            if field.name == "nuclear_role":
                continue
            value = getattr(self, field.name)
            if value is not None:
                require_finite_number(field.name, value)

        for name in ("target_reliability", "grid_reliability",
                     "nuc_forced_outage_rate", "diesel_fail_to_start"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be in [0, 1]; got {value!r}")

        if self.diesel_forced_outage_rate is not None and not (
            0.0 <= self.diesel_forced_outage_rate <= 1.0
        ):
            raise ValueError("diesel_forced_outage_rate must be in [0, 1]")

        if self.reactor_size_mw <= 0:
            raise ValueError("reactor_size_mw must be > 0")
        for name in ("peak_demand_mw", "grid_import_capacity_mw",
                     "diesel_total_capacity_mw"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")

        if self.project_duration_years < 1:
            raise ValueError("project_duration_years must be >= 1")
        if self.commissioning_interval_months < 1:
            raise ValueError("commissioning_interval_months must be >= 1")
        if self.first_nuclear_start_year < 1:
            raise ValueError("first_nuclear_start_year must be >= 1")
        if self.starting_nuclear_batch < 1:
            raise ValueError("starting_nuclear_batch must be >= 1")

        if self.refueling_cycle_months < 1:
            raise ValueError("refueling_cycle_months must be >= 1")
        if not 0 <= self.refueling_duration_months <= self.refueling_cycle_months:
            raise ValueError(
                "refueling_duration_months must be between 0 and "
                "refueling_cycle_months"
            )

    # ------------------------------------------------------------------ #
    # role helpers
    # ------------------------------------------------------------------ #
    def is_secondary(self) -> bool:
        """True when nuclear only fills the gap left by grid + diesel."""
        return self.nuclear_role == SECONDARY

    @property
    def diesel_unavailability(self) -> float:
        """P(diesel capacity unavailable) for the SECONDARY state enumeration.

        Prefers diesel_forced_outage_rate (correct for continuously dispatched
        diesel); falls back to diesel_fail_to_start as a simplification.
        """
        if self.diesel_forced_outage_rate is None:
            return self.diesel_fail_to_start
        return self.diesel_forced_outage_rate

    @property
    def diesel_probability_used(self) -> float:
        """The diesel-unavailability probability the active model consumes."""
        if self.is_secondary():
            return self.diesel_unavailability
        return self.diesel_fail_to_start

    # ------------------------------------------------------------------ #
    # sizing (NOT the reliability boundary -- see module docstring)
    # ------------------------------------------------------------------ #
    def nuclear_capacity_required_mw(self) -> float:
        """Nuclear MW the nominal dispatch asks nuclear to supply."""
        if self.is_secondary():
            return max(
                0.0,
                self.peak_demand_mw
                - self.grid_import_capacity_mw
                - self.diesel_total_capacity_mw,
            )
        return self.peak_demand_mw

    def base_units_needed(self) -> int:
        """Return the nominal nuclear fleet size for the configured role.

        Primary operation uses the full facility demand and requires at least one
        unit. Secondary operation uses the demand remaining after nominal grid and
        diesel capacity and may therefore require zero nuclear units.
        """
        need = math.ceil(self.nuclear_capacity_required_mw() / self.reactor_size_mw)
        return max(0, need) if self.is_secondary() else max(1, need)

    def num_units(self) -> int:
        """Units implied by FULL peak demand and reactor size: ceil(D / S).

        Role-independent and unchanged from the original contract.  Model code
        should use base_units_needed() or an explicit scenario fleet size.
        """
        return max(1, math.ceil(self.peak_demand_mw / self.reactor_size_mw))

    def num_months(self) -> int:
        return self.project_duration_years * 12

    # ------------------------------------------------------------------ #
    # (de)serialization -- JSON examples and the CLI
    # ------------------------------------------------------------------ #
    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        return tuple(f.name for f in fields(cls))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ReliabilityInputs":
        """Build inputs from a mapping, rejecting unknown keys (typo guard)."""
        unknown = sorted(set(data) - set(cls.field_names()))
        if unknown:
            raise ValueError(
                f"Unknown reliability input key(s): {unknown}. "
                f"Valid keys: {sorted(cls.field_names())}"
            )
        return cls(**dict(data))

    @classmethod
    def from_json(cls, path: str | Path) -> "ReliabilityInputs":
        with open(path, "r", encoding="utf-8") as stream:
            raw = json.load(stream)
        if not isinstance(raw, dict):
            raise ValueError("Reliability JSON root must be an object")
        return cls.from_dict(raw)

    def to_dict(self) -> dict[str, Any]:
        """Every input field, including optional fields left at None."""
        return {name: getattr(self, name) for name in self.field_names()}

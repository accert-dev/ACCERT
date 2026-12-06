"""Shared validation helpers for APEX public input models."""

from __future__ import annotations

import math
from numbers import Real


def require_finite_number(name: str, value: object) -> None:
    """Reject non-numeric, boolean, NaN, and infinite public inputs."""
    if (
        isinstance(value, bool)
        or not isinstance(value, Real)
        or not math.isfinite(value)
    ):
        raise ValueError(f"{name} must be a finite number; got {value!r}")

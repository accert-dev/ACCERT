"""ACCERT coupling hooks for the EXT_* override mechanism.

ACCERT computes OCC and related cost components and supplies them through
ExternalOverrides. External OCC is interpreted as a USD2025 first-unit/BOAK
value and is not re-escalated. Configured learning and multi-unit savings
remain active for later units.

Reference: APEX Technical Documentation, Sections 3.2 and 4.
"""

from __future__ import annotations

from apex.io.inputs import ExternalOverrides


def wrap_with_override(
    internal_formula: str,
    ext_enabled_name: str,
    ext_value_name: str,
) -> str:
    """Return an Excel IF wrapper for an enabled external override."""
    body = internal_formula.lstrip("=")
    return f'=IF({ext_enabled_name}="Yes",{ext_value_name},{body})'


def bypass_when_ext(
    factor_formula: str,
    ext_enabled_name: str,
) -> str:
    """Return a generic factor-bypass formula.

    Do not use this helper for OCC or FOM. External OCC remains subject
    to learning and multi-unit savings. External FOM directly replaces
    fixed O&M, while total O&M is reverse-calculated for display.
    """
    body = factor_formula.lstrip("=")
    return f'=IF({ext_enabled_name}="Yes",1,{body})'


def apply_overrides_numeric(
    overrides: ExternalOverrides,
    **internal: float,
) -> dict[str, float]:
    """Apply enabled numeric cost overrides.

    Contingency remains informational and is intentionally not applied.
    """
    effective = dict(internal)

    for name in ("occ", "fom", "vom", "fuel", "gcc"):
        if name not in effective:
            continue

        enabled, value = getattr(overrides, name)
        if enabled:
            effective[name] = value

    return effective

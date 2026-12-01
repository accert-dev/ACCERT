"""MACRS depreciation -> Present Value of Depreciation (PVD).

Reference: APEX Technical Documentation,
§2.2 Present Value of Depreciation.

PVD = sum over years of  schedule[i] / (1 + wacc_nominal)^(i+1).

Validated against the APEX reference value (15-yr MACRS, WACC_nom 6.458%):
    PVD(15-yr) = 0.6363
"""

from __future__ import annotations

from apex.core.constants import MACRS_15YR, MACRS_5YR


def pvd(schedule: tuple[float, ...], wacc_nominal: float) -> float:
    """Present Value of Depreciation for a MACRS schedule at a nominal WACC."""
    return sum(frac / (1 + wacc_nominal) ** (i + 1) for i, frac in enumerate(schedule))


def pvd_15yr(wacc_nominal: float) -> float:
    """PVD for the 15-yr MACRS schedule (Section 45U existing-nuclear path)."""
    return pvd(MACRS_15YR, wacc_nominal)


def pvd_5yr(wacc_nominal: float) -> float:
    """PVD for the 5-yr MACRS schedule (Section 45Y/48E new-nuclear path)."""
    return pvd(MACRS_5YR, wacc_nominal)

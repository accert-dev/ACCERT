"""Data-center characterization: IT-load share and DC load factor as functions
of the cooling COP.

Reference: APEX Technical Documentation, §5.2 IT Load Share & DC Load Factor.

The COP-based IT-load-share and DC-load-factor fits derive from:
Cho, S.-B., Aziz, M.A.B., Lindley, B., Grunloh, T.P., Brooks, C., and Stauff, N.
(Sept. 2026) "Nuclear-Absorption Chiller Systems for Data Centers: A Comprehensive
Design Space Evaluation," Cell Reports Physical Science (in press).
"""

from __future__ import annotations

from apex.core.constants import COP_IT_POLY, COP_DC_POLY


def _poly3(coeffs: tuple[float, float, float, float], x: float) -> float:
    c3, c2, c1, c0 = coeffs
    return c3 * x**3 + c2 * x**2 + c1 * x + c0


def it_share(cop: float) -> float:
    """IT-load share of data-center power draw (fraction) at a given COP."""
    return _poly3(COP_IT_POLY, cop)


def dc_load_factor(cop: float) -> float:
    """Data-center load factor (fraction) at a given COP."""
    return _poly3(COP_DC_POLY, cop)

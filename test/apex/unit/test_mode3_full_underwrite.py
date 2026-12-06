"""Mode 3 full-underwrite accounting identities.

P_M3 = (F + (v - q) * E_N - R_settle) / E_DC,  R_settle = (E_N - E_DC) * p_grid

VOM/fuel (v) are incurred on nuclear generation E_N; the full plant PTC (q * E_N)
offsets the buyer's obligation; the settlement is signed.
"""

from __future__ import annotations

import math

from apex.core import lcoe

F_MILLION = 500.0   # annual fixed requirement, million $
V = 14.0            # VOM + fuel, $/MWh
Q = 18.0            # effective PTC, $/MWh
P_GRID = 35.0       # $/MWh


def _m3(e_n: float, e_dc: float, v: float = V, q: float = Q) -> float:
    return lcoe.mode3_shared_risk_std(F_MILLION, e_n, e_dc, e_n - e_dc, P_GRID, v, q)


def test_surplus_credits_exports_at_the_merchant_margin():
    e_n, e_dc = 8.0e6, 6.0e6
    expected = (F_MILLION * 1e6 + V * e_dc - (e_n - e_dc) * (P_GRID - V) - Q * e_n) / e_dc
    assert math.isclose(_m3(e_n, e_dc), expected, rel_tol=1e-12)


def test_shortfall_charges_vom_only_on_nuclear_and_grid_price_on_the_gap():
    e_n, e_dc = 6.0e6, 8.0e6
    expected = (F_MILLION * 1e6 + V * e_n + (e_dc - e_n) * P_GRID - Q * e_n) / e_dc
    assert math.isclose(_m3(e_n, e_dc), expected, rel_tol=1e-12)


def test_load_matched_reduces_to_fixed_plus_vom_minus_ptc():
    e = 7.0e6
    assert math.isclose(_m3(e, e), F_MILLION * 1e6 / e + V - Q, rel_tol=1e-12)


def test_ptc_is_full_underwrite_scaled_by_nuclear_over_dc():
    e_n, e_dc = 8.0e6, 5.0e6
    ptc_effect = _m3(e_n, e_dc, q=0.0) - _m3(e_n, e_dc, q=Q)
    assert math.isclose(ptc_effect, Q * e_n / e_dc, rel_tol=1e-12)


def test_vom_is_billed_on_nuclear_generation_not_dc_consumption():
    e_n, e_dc = 8.0e6, 5.0e6
    vom_effect = _m3(e_n, e_dc, v=V) - _m3(e_n, e_dc, v=0.0)
    assert math.isclose(vom_effect, V * e_n / e_dc, rel_tol=1e-12)

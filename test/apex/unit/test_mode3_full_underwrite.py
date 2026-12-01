"""Mode 3 full-underwrite accounting identities.

P_M3 = (F + (v - q) * E_N - R_settle) / E_DC,  R_settle = (E_N - E_DC) * p_grid

VOM/fuel (v) are incurred on nuclear generation E_N; the full plant PTC (q * E_N)
offsets the buyer's obligation; the settlement is signed.
"""

from __future__ import annotations

import math
import re

import openpyxl
import pytest

from apex import excel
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


def _mode3_b13_formulas(workbook):
    for ws in workbook.worksheets:
        label = ws["A13"].value
        if isinstance(label, str) and label.startswith("Effective PPA (Mode 3)"):
            yield ws.title, ws["B13"].value


@pytest.mark.parametrize(
    "builder",
    [excel.build_greenfield_workbook, excel.build_c2n_workbook, excel.build_uprate_workbook],
)
def test_excel_b13_uses_full_underwrite_structure(tmp_path, builder):
    out = tmp_path / "scenario.xlsx"
    builder(str(out))
    formulas = list(_mode3_b13_formulas(openpyxl.load_workbook(out, data_only=False)))
    assert formulas, "no Mode 3 DCF sheet found"

    for title, formula in formulas:
        f = formula.replace(" ", "")
        for row in ("C82:DB82", "C85:DB85", "C86:DB86", "C17:DB17"):
            assert row in f, (title, row)
        # Positive VOM cost on PPA plant generation inside the numerator ...
        assert re.search(r"\+[^+\-]*\*NPV\([^)]*C82:DB82\)", f), (title, formula)
        # ... and no trailing unscaled VOM adder after the DC-consumption divisor.
        assert f.rstrip(")").endswith("C86:DB86"), (title, formula)

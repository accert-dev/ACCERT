"""Regression tests for shared numeric constants."""

from __future__ import annotations

from apex.core import constants as C
from conftest import assert_close


def test_macrs_15yr_sums_to_one():
    assert_close(sum(C.MACRS_15YR), 1.0, rtol=1e-9)
    assert len(C.MACRS_15YR) == 16


def test_macrs_5yr_sums_to_one():
    assert_close(sum(C.MACRS_5YR), 1.0, rtol=1e-9)
    assert len(C.MACRS_5YR) == 6


def test_cop_polynomials_have_four_coeffs():
    assert len(C.COP_IT_POLY) == 4
    assert len(C.COP_DC_POLY) == 4

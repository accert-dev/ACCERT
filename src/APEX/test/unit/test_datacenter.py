"""Tests for data-center load-share calculations and Excel formula metadata."""

from __future__ import annotations

from apex.core import datacenter as dc


def test_it_share_reasonable_at_cop_5_2():
    # IT share should be a fraction in (0, 1) at the reference COP.
    v = dc.it_share(5.2)
    assert 0.0 < v < 1.0


def test_dc_load_factor_reasonable_at_cop_5_2():
    v = dc.dc_load_factor(5.2)
    assert 0.0 < v < 1.5  # load factor fit can slightly exceed 1 before clamping


def test_it_share_spec_builds_excel_formula():
    spec = dc.it_share_spec(cop_cell="B13", target_cell="B14")
    assert spec.cell == "B14"
    assert spec.formula.startswith("=")
    assert "B13" in spec.formula

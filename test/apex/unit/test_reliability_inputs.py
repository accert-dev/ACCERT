"""Tests for the reliability input contract and derived quantities."""

from __future__ import annotations

from apex.reliability import ReliabilityInputs


def test_defaults_match_legacy_script():
    r = ReliabilityInputs()
    assert r.target_reliability == 0.99995
    assert r.grid_reliability == 0.999985
    assert r.peak_demand_mw == 1000.0
    assert r.reactor_size_mw == 100.0
    assert r.project_duration_years == 20
    assert r.nuclear_role == "Primary"


def test_num_units_ceiling():
    # 1000 MW peak / 100 MW per unit -> 10 units.
    assert ReliabilityInputs(peak_demand_mw=1000, reactor_size_mw=100).num_units() == 10
    # 1050 / 100 -> ceil -> 11.
    assert ReliabilityInputs(peak_demand_mw=1050, reactor_size_mw=100).num_units() == 11


def test_num_months():
    assert ReliabilityInputs(project_duration_years=20).num_months() == 240


def test_reliability_input_is_immutable():
    r = ReliabilityInputs()
    try:
        r.peak_demand_mw = 5.0  # frozen -> should raise
    except Exception:
        return
    raise AssertionError("ReliabilityInputs should be frozen/immutable")

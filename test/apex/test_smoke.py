"""Smoke tests for package imports, version metadata, and the public API."""

from __future__ import annotations

import apex
from apex.io.inputs import ScenarioInput


def test_version_present():
    assert apex.__version__ == "0.1.0"
    assert "APEX" in apex.MANUAL_REV


def test_public_api_exists():
    for name in ("run_greenfield", "run_c2n", "run_uprate", "compute_lcoe", "run_reliability"):
        assert hasattr(apex, name), f"missing public API: {name}"


def test_scenario_input_defaults():
    inp = ScenarioInput()
    assert inp.technical.unit_capacity_mwe == 1000.0
    assert inp.financial.debt_share == 0.80
    assert inp.dollar_year == "USD2025"


def test_scenario_input_is_immutable():
    inp = ScenarioInput()
    try:
        inp.dc_peak_load_mwe = 42.0  # frozen dataclass -> should raise
    except Exception:
        return
    raise AssertionError("ScenarioInput should be frozen/immutable")

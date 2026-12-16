"""Consistency of the UQ and sensitivity tools (apex.analysis) with the engine.

The UQ and sensitivity tools must reproduce a normal APEX run: their
Deterministic row / baseline equals compute_lcoe for the canonical defaults,
the one-variable UQ cases are centred on the scenario's own values, storage
follows the scenario (off by default), and ACCERT-style overrides are applied
as entered.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

import apex
from apex.analysis import common as ac
from apex.analysis import sensitivity as se
from apex.analysis import uprate_model as au
from apex.analysis import uprate_uq as auq
from apex.analysis import uq
from apex.io.inputs import ExternalOverrides, ScenarioInput, StorageInputs

_NPP = ["greenfield", "c2n"]


def _phased(modes) -> dict:
    return {m: getattr(modes, attr) for m, attr in ac._PHASED_ATTR.items()}


def test_storage_is_off_by_default_in_every_tool():
    assert uq.STORAGE_ENABLED is False
    assert se.STORAGE_ENABLED is False
    assert auq.STORAGE_ENABLED is False
    assert au.UprateInputs().bess_enabled is False


@pytest.mark.parametrize("scenario", _NPP)
def test_baseline_is_the_canonical_default_scenario(scenario):
    assert ac.baseline(scenario, {}) == getattr(ScenarioInput, f"{scenario}_defaults")()


@pytest.mark.parametrize("scenario", _NPP)
def test_uq_deterministic_row_equals_compute_lcoe_for_defaults(scenario):
    res = uq.run_scenario(scenario, 4, np.random.default_rng(0), overrides={})
    ref = _phased(apex.compute_lcoe(ac.default_scenario(scenario), scenario))
    for mode, value in ref.items():
        assert res["deterministic"][mode] == pytest.approx(value, abs=1e-9), mode


@pytest.mark.parametrize("scenario", _NPP)
def test_sensitivity_baseline_equals_compute_lcoe_for_defaults(scenario):
    res = se.run_scenario(scenario, 3, overrides={})
    ref = _phased(apex.compute_lcoe(ac.default_scenario(scenario), scenario))
    for mode, value in ref.items():
        assert res["base_prices"][mode] == pytest.approx(value, abs=1e-9), mode


@pytest.mark.parametrize("scenario", _NPP)
@pytest.mark.parametrize("storage", [False, True])
def test_one_variable_cases_are_centred_on_the_scenario(scenario, storage, monkeypatch):
    """A draw with every input at its held value reproduces the Deterministic
    row, also with storage on and with as-typed sheet overrides."""
    monkeypatch.setattr(uq, "STORAGE_ENABLED", storage)
    monkeypatch.setattr(uq, "VINTAGE_MULT_OVERRIDE", 1.9)
    ov = {"occ_1st": 9000.0, "total_om_value": 30.0,
          "wacc_real_value": 0.05, "learning_rate_value": 0.12}
    res = uq.run_scenario(scenario, 3, np.random.default_rng(1), overrides=dict(ov))
    base, det = res["base"], res["deterministic"]
    held = ac.scenario_values(scenario, base, vintage_mult=1.9,
                              occ_1st=ov["occ_1st"], total_om_value=ov["total_om_value"])
    price = ac.evaluate_sampled(
        scenario, base, occ_1st=held["occ"], total_om=held["om"], fuel=held["fuel"],
        duration=held["duration"], wacc_real_target=held["wacc"],
        vintage_mult=1.9, learning_rate_value=ov["learning_rate_value"])
    for mode in ac.MODES:
        assert price[mode] == pytest.approx(det[mode], abs=1e-9), mode


def test_held_values_are_the_scenario_values_not_the_anchors():
    held = ac.scenario_values("greenfield", ac.default_scenario("greenfield"))
    assert held["wacc"] == pytest.approx(0.03859, abs=1e-4)   # scenario real WACC
    assert held["fuel"] == pytest.approx(11.33, abs=1e-9)     # 10.30 x 1.1
    assert ac.fuel_anchors3(ac.default_scenario("greenfield"))[1] == pytest.approx(11.33)


@pytest.mark.parametrize("scenario", _NPP)
def test_ext_overrides_are_applied_as_entered(scenario):
    """--vom-value / --fuel-value / --gcc-value (the dashboard sends them for a
    direct edit or EXT_VOM / EXT_FUEL / EXT_GCC) equal the engine's own flat
    overrides; GCC is NOT re-multiplied by the cost vintage."""
    base = ac.baseline(scenario, {"vom_value": 4.0, "fuel_value": 15.0, "gcc_value": 300.0})
    expected = replace(ac.default_scenario(scenario), overrides=ExternalOverrides(
        vom=(True, 4.0), fuel=(True, 15.0), gcc=(True, 300.0)))
    assert base == expected
    assert ac.components(scenario, base)["gcc"] == pytest.approx(300.0)
    ref = _phased(apex.compute_lcoe(expected, scenario))
    got = ac.evaluate_deterministic(scenario, base, vintage_mult=1.5)
    plain = ac.evaluate_deterministic(scenario, base)
    for mode, value in ref.items():
        assert plain[mode] == pytest.approx(value, abs=1e-9), mode
        assert got[mode] != pytest.approx(value, abs=1e-6), mode  # OCC/O&M still scale


@pytest.mark.parametrize("storage", [False, True])
def test_uprate_model_matches_numeric_engine(storage):
    engine_inp = ScenarioInput.uprate_defaults()
    if storage:
        engine_inp = replace(engine_inp, storage=StorageInputs(enabled=True))
    ref = _phased(apex.compute_lcoe(engine_inp, "uprate"))
    model = au.price_uprate(au.UprateInputs(bess_enabled=storage))
    for mode, value in ref.items():
        assert model[mode] == pytest.approx(value, abs=1e-4), mode


@pytest.mark.parametrize("storage", [False, True])
def test_uprate_one_variable_cases_are_centred_on_the_scenario(storage, monkeypatch):
    monkeypatch.setattr(auq, "STORAGE_ENABLED", storage)
    res = auq.run_uprate(3, np.random.default_rng(1))
    det_res = au.price_uprate(auq._inputs_for())
    held = auq._scenario_values(det_res)
    price = au.price_uprate(auq._inputs_for(
        occ=held["occ"], om=held["om"], fuel=held["fuel"],
        duration=held["duration"], wacc=held["wacc"]))
    for mode in ac.MODES:
        assert price[mode] == pytest.approx(res["deterministic"][mode], abs=1e-9), mode

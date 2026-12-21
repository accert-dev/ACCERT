"""UQ and sensitivity driven from a scenario JSON file, from Python and from
the `apex` command line, without any workbook input."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

import apex
from apex.analysis import run_sensitivity, run_uq
from apex.analysis import sensitivity as se
from apex.analysis import uq
from apex.cli import main as apex_main
from apex.io.config import load_scenario

MODES = ("mode1", "mode2", "mode3", "mode4")
SCENARIO = {
    "technical": {"n_units": 4},
    "dc_peak_load_mwe": 4000.0,
    "storage": {"enabled": True, "bess_duration_hr": 6.0},
    "overrides": {"fuel": [True, 9.5]},
}


@pytest.fixture
def scenario_file(tmp_path):
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps(SCENARIO))
    return path


@pytest.fixture(autouse=True)
def _restore_tool_settings(monkeypatch):
    # The command-line entry points set module-level options; put them back.
    for module in (uq, se):
        for name in ("STORAGE_ENABLED", "STORAGE_FORCE_OFF", "VINTAGE_MULT_OVERRIDE"):
            monkeypatch.setattr(module, name, getattr(module, name))
    for name in ("CONSERVATIVE_PERCENTILE", "TARGET_PRICE", "CORRELATIONS_ON"):
        monkeypatch.setattr(uq, name, getattr(uq, name))


def _phased(inp, scenario="greenfield"):
    m = apex.compute_lcoe(inp, scenario)
    return {"mode1": m.mode1_lcoe_phased, "mode2": m.mode2_ppa_phased,
            "mode3": m.mode3_ppa_phased, "mode4": m.mode4_ppa_phased}


def _assert_prices(actual, expected):
    for mode in MODES:
        assert actual[mode] == pytest.approx(expected[mode], abs=1e-9), mode


@pytest.mark.parametrize("scenario", ["greenfield", "c2n"])
def test_run_uq_starts_from_the_json_scenario(scenario_file, scenario):
    inp = load_scenario(scenario_file, scenario=scenario)
    assert inp.storage.enabled
    res = run_uq(inp, scenario, n=50, seed=1)
    _assert_prices(res["deterministic"], _phased(inp, scenario))


def test_run_sensitivity_starts_from_the_json_scenario(scenario_file):
    inp = load_scenario(scenario_file, scenario="greenfield")
    res = run_sensitivity(inp, "greenfield", points=3)
    base = _phased(inp)
    _assert_prices(res["base_prices"], base)
    # The storage bar scales the scenario's own 6-hour battery around the baseline.
    bars = {label: (lo, hi) for label, lo, hi in res["tornado"]["mode1"]}
    lo, hi = bars["Storage capital cost (x)"]
    assert lo < base["mode1"] < hi


def test_cli_uq_input_and_json_summary(scenario_file, tmp_path):
    out_json = tmp_path / "uq.json"
    assert apex_main(["uq", "--input", str(scenario_file), "--scenarios", "greenfield",
                      "--n", "40", "--seed", "3", "--out", str(tmp_path / "uq.xlsx"),
                      "--json-out", str(out_json)]) == 0
    summary = json.loads(out_json.read_text())["greenfield"]
    inp = load_scenario(scenario_file, scenario="greenfield")
    _assert_prices(summary["deterministic"], _phased(inp))
    assert set(summary["cases"]) == {"OCC", "O&M", "Fuel", "Duration", "WACC", "Accumulated"}
    assert (tmp_path / "uq.xlsx").exists()


def test_cli_sensitivity_input_and_json_summary(scenario_file, tmp_path):
    out_json = tmp_path / "sens.json"
    assert apex_main(["sensitivity", "--input", str(scenario_file),
                      "--scenarios", "greenfield", "--points", "3",
                      "--out", str(tmp_path / "sens.xlsx"),
                      "--json-out", str(out_json)]) == 0
    summary = json.loads(out_json.read_text())["greenfield"]
    _assert_prices(summary["baseline"], _phased(load_scenario(scenario_file, scenario="greenfield")))
    assert any(bar["parameter"].startswith("Storage") for bar in summary["tornado"]["mode1"])


def test_no_storage_flag_switches_json_storage_off(scenario_file, tmp_path):
    out_json = tmp_path / "uq.json"
    apex_main(["uq", "--input", str(scenario_file), "--scenarios", "greenfield",
               "--n", "20", "--no-storage", "--out", str(tmp_path / "uq.xlsx"),
               "--json-out", str(out_json)])
    inp = load_scenario(scenario_file, scenario="greenfield")
    no_storage = replace(inp, storage=replace(inp.storage, enabled=False))
    _assert_prices(json.loads(out_json.read_text())["greenfield"]["deterministic"],
                   _phased(no_storage))


def test_flags_apply_on_top_of_json_and_keep_its_overrides(scenario_file, tmp_path):
    out_json = tmp_path / "uq.json"
    apex_main(["uq", "--input", str(scenario_file), "--scenarios", "greenfield",
               "--n", "20", "--vom-value", "4.0", "--out", str(tmp_path / "uq.xlsx"),
               "--json-out", str(out_json)])
    inp = load_scenario(scenario_file, scenario="greenfield")
    both = replace(inp, overrides=replace(inp.overrides, vom=(True, 4.0)))
    assert both.overrides.fuel == (True, 9.5)
    _assert_prices(json.loads(out_json.read_text())["greenfield"]["deterministic"],
                   _phased(both))


@pytest.mark.parametrize("tool", ["uprate-uq", "uprate-sensitivity"])
def test_uprate_tools_run_from_the_apex_command(tool, tmp_path):
    out = tmp_path / f"{tool}.xlsx"
    extra = ["--n", "20", "--seed", "1"] if tool == "uprate-uq" else ["--points", "3"]
    assert apex_main([tool, *extra, "--out", str(out)]) == 0
    assert out.exists()


@pytest.mark.parametrize("tool", ["uq", "uprate-uq"])
def test_uq_tools_need_at_least_two_scenarios(tool, tmp_path):
    out = tmp_path / f"{tool}.xlsx"
    with pytest.raises(SystemExit) as exc:
        apex_main([tool, "--n", "1", "--out", str(out)])
    assert exc.value.code == 2
    assert not out.exists()


@pytest.mark.parametrize("tool, extra", [("uq", ["--n", "20"]),
                                         ("sensitivity", ["--points", "3"])])
def test_json_out_creates_its_folder(tool, extra, scenario_file, tmp_path):
    out_json = tmp_path / "results" / tool / "summary.json"
    assert apex_main([tool, "--input", str(scenario_file), "--scenarios", "greenfield",
                      *extra, "--out", str(tmp_path / f"{tool}.xlsx"),
                      "--json-out", str(out_json)]) == 0
    assert "greenfield" in json.loads(out_json.read_text())

"""Input-file loader tests: dict -> ScenarioInput, round-trip, and the bundled
tutorial example."""

from __future__ import annotations

from pathlib import Path

import apex
from apex.io.config import scenario_from_dict, load_scenario, save_scenario

TUTORIAL = Path(__file__).resolve().parents[3] / "tutorial" / "apex" / "scenario_example.json"


def test_scenario_from_dict_nested_and_overrides():
    inp = scenario_from_dict({
        "technical": {"unit_capacity_mwe": 1000.0, "n_units": 6},
        "tax": {"credit_type": "ITC", "itc_pct": 0.30},
        "dollar_year": "USD2025",
        "overrides": {"occ": [True, 6200.0]},
    })
    assert inp.technical.n_units == 6
    assert inp.tax.credit_type == "ITC"
    assert inp.overrides.occ == (True, 6200.0)   # JSON array -> tuple


def test_round_trip(tmp_path):
    inp = apex.io.ScenarioInput()
    p = tmp_path / "s.json"
    save_scenario(inp, p)
    assert load_scenario(p) == inp


def test_tutorial_example_loads_and_runs():
    inp = load_scenario(TUTORIAL)
    assert inp.technical.n_units == 6
    assert inp.occ_assumption == "Conservative"
    r = apex.run_greenfield(inp)
    # Capital chain matches the reference spreadsheet for this case.
    assert abs(r.occ_1st_unit_per_kwe - 8245.93) < 1.0
    assert abs(r.tci_all_at_once_per_kwe - 8356.68) < 2.0


RELIABILITY_TUTORIAL = (Path(__file__).resolve().parents[3]
                        / "tutorial" / "apex" / "reliability_example.json")


def test_reliability_loader_and_round_trip(tmp_path):
    from apex.io.config import load_reliability, save_reliability
    inp = load_reliability(RELIABILITY_TUTORIAL)
    assert inp.reactor_size_mw == 300
    assert inp.peak_demand_mw == 1000
    assert inp.nuclear_role == "Primary"
    p = tmp_path / "r.json"
    save_reliability(inp, p)
    assert load_reliability(p) == inp


def test_reliability_json_builds_workbook(tmp_path):
    from apex.io.config import load_reliability
    out = tmp_path / "rel.xlsx"
    apex.run_reliability(load_reliability(RELIABILITY_TUTORIAL), out_path=str(out))
    assert out.exists()

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytestmark = pytest.mark.workflow

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import apex
from apex.integration import accert as bridge
from apex.integration.accert import (
    accert_overrides,
    build_apex_input,
    check_scenario,
    main,
    read_accert_occ,
    run_apex,
)
from apex.io.config import scenario_from_dict

AP1000_SCENARIO = PROJECT_ROOT / "tutorial" / "apex" / "AP1000.apex.json"

def _write_post_csv(path, occ_per_kw=7395.07, year=2025, electric_mw=2234.0):
    """Write a post-process CSV with the same columns ACCERT writes."""
    rows = []
    for metric, per_kw in (("total_direct_cost", 3830.06), ("total_OCC", occ_per_kw)):
        rows.append({
            "metric": metric,
            "value_dollar": per_kw * electric_mw * 1000 / 1.28,
            "value_million_dollar": per_kw * electric_mw / 1000 / 1.28,
            "value_escalated_dollar": per_kw * electric_mw * 1000,
            "value_escalated_million_dollar": per_kw * electric_mw / 1000,
            "value_escalated_dollar_per_kw": per_kw,
            "escalated_dollar_year": year,
        })
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def _scenario(tmp_path, **changes):
    data = json.loads(AP1000_SCENARIO.read_text())
    technical = changes.pop("technical", {})
    data["technical"].update(technical)
    data.update(changes)
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps(data))
    return path


@pytest.fixture
def post_csv(tmp_path):
    return _write_post_csv(tmp_path / "ap1000_post_test.csv")


def test_read_accert_occ(post_csv):
    accert = read_accert_occ(post_csv)
    assert accert["occ"] == pytest.approx(7395.07)
    assert accert["dollar_year"] == 2025
    assert accert["electric_mw"] == pytest.approx(2234.0)
    assert read_accert_occ(post_csv, "total_direct_cost")["occ"] == pytest.approx(3830.06)


def test_missing_metric(post_csv):
    with pytest.raises(ValueError, match="owner_cost"):
        read_accert_occ(post_csv, "owner_cost")


def test_missing_power(tmp_path):
    post_csv = _write_post_csv(tmp_path / "p.csv", occ_per_kw=float("nan"))
    with pytest.raises(ValueError, match="Electric power"):
        read_accert_occ(post_csv)


def test_wrong_accert_file(tmp_path):
    other = tmp_path / "ap1000_upd_acc_test.csv"
    pd.DataFrame([{"code_of_account": "2", "total_cost": 1.0}]).to_csv(other, index=False)
    with pytest.raises(ValueError, match="not a current ACCERT post-process file"):
        read_accert_occ(other)


def test_missing_dollar_year_is_an_error(tmp_path):
    post_csv = _write_post_csv(tmp_path / "p.csv")
    pd.read_csv(post_csv).drop(columns="escalated_dollar_year").to_csv(post_csv, index=False)
    with pytest.raises(ValueError, match="escalated_dollar_year"):
        read_accert_occ(post_csv)


def test_other_dollar_year_is_rejected(tmp_path):
    post_csv = _write_post_csv(tmp_path / "p.csv", year=2024)
    with pytest.raises(ValueError, match="2024 dollars"):
        accert_overrides(post_csv)


def test_build_keeps_scenario_and_other_overrides(tmp_path, post_csv, capsys):
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps({
        "technical": {"unit_capacity_mwe": 1117.0, "n_units": 2},
        "overrides": {"fom": [True, 150.0], "occ": [True, 5000.0]},
    }))

    data = build_apex_input(post_csv, scenario)

    assert data["technical"] == {"unit_capacity_mwe": 1117.0, "n_units": 2}
    assert data["overrides"]["occ"] == [True, pytest.approx(7395.07)]
    assert data["overrides"]["fom"] == [True, 150.0]
    assert data["overrides"]["source_label"] == "ACCERT"
    assert "OCC override 5000.0" in capsys.readouterr().out


def test_xlsx_needs_run(post_csv):
    with pytest.raises(SystemExit):
        main(["--post-csv", str(post_csv), "--xlsx", "out.xlsx"])


def test_cli_writes_apex_input(tmp_path, post_csv, capsys):
    out = tmp_path / "apex_input.json"

    assert main(["--post-csv", str(post_csv), "--scenario", str(AP1000_SCENARIO),
                 "-o", str(out)]) == 0

    assert json.loads(out.read_text())["overrides"]["occ"] == [True, pytest.approx(7395.07)]
    printed = capsys.readouterr().out
    assert "7,395.07 $/kWe (USD2025)" in printed
    assert "WARNING" not in printed


def test_cli_requires_explicit_cost_basis_override(tmp_path, post_csv, capsys):
    scenario = _scenario(tmp_path, apply_multi_unit_saving=True)
    out = tmp_path / "apex_input.json"

    with pytest.raises(ValueError, match="cost-basis mismatch"):
        main([
            "--post-csv",
            str(post_csv),
            "--scenario",
            str(scenario),
            "-o",
            str(out),
        ])

    assert main([
        "--post-csv",
        str(post_csv),
        "--scenario",
        str(scenario),
        "-o",
        str(out),
        "--allow-cost-basis-mismatch",
    ]) == 0
    assert "WARNING: ACCERT costed the whole" in capsys.readouterr().out


def test_apex_uses_accert_occ(post_csv):
    data = build_apex_input(post_csv, AP1000_SCENARIO)
    coupled = run_apex(data, "greenfield")
    baseline = apex.run_greenfield(
        scenario_from_dict(json.loads(AP1000_SCENARIO.read_text()), scenario="greenfield")
    )

    assert coupled.occ_1st_unit_per_kwe == pytest.approx(7395.07)
    assert coupled.effective_avg_occ_per_kwe == pytest.approx(7395.07)
    assert coupled.modes.mode1_lcoe_std > baseline.modes.mode1_lcoe_std > 0


def test_tutorial_scenario_has_no_warnings(post_csv):
    data = build_apex_input(post_csv, AP1000_SCENARIO)
    assert check_scenario(data, "greenfield", 2234.0) == []


def test_other_apex_dollar_year_is_rejected(tmp_path, post_csv):
    data = build_apex_input(post_csv, _scenario(tmp_path, dollar_year="USD2022"))
    with pytest.raises(ValueError, match="USD2022"):
        check_scenario(data, "greenfield", 2234.0)


def test_rejects_when_apex_reduces_whole_site_occ(tmp_path, post_csv):
    data = build_apex_input(post_csv, _scenario(tmp_path, apply_multi_unit_saving=True))
    with pytest.raises(ValueError, match="cost-basis mismatch"):
        check_scenario(data, "greenfield", 2234.0)


def test_allows_whole_site_occ_mismatch_when_explicit(tmp_path, post_csv):
    data = build_apex_input(post_csv, _scenario(tmp_path, apply_multi_unit_saving=True))
    warnings = check_scenario(
        data,
        "greenfield",
        2234.0,
        allow_cost_basis_mismatch=True,
    )
    assert len(warnings) == 1
    assert "whole 2,234 MWe site" in warnings[0]


def test_rejects_when_phasing_applies_learning(tmp_path, post_csv):
    data = build_apex_input(post_csv, _scenario(tmp_path, phasing_strategy="One by one"))
    with pytest.raises(ValueError, match="cost-basis mismatch"):
        check_scenario(data, "greenfield", 2234.0)

    warnings = check_scenario(
        data,
        "greenfield",
        2234.0,
        allow_cost_basis_mismatch=True,
    )
    assert len(warnings) == 1
    assert "lowers the average OCC from 7,395.07 to 7,095.6" in warnings[0]


def test_no_warning_when_accert_costed_one_unit(tmp_path):
    post_csv = _write_post_csv(tmp_path / "p.csv", electric_mw=1117.0)
    data = build_apex_input(post_csv, _scenario(tmp_path, apply_multi_unit_saving=True))
    assert check_scenario(data, "greenfield", 1117.0) == []


def test_rejects_capacity_mismatch_by_default(tmp_path, post_csv):
    scenario = _scenario(tmp_path, technical={"unit_capacity_mwe": 300.0, "n_units": 4})
    data = build_apex_input(post_csv, scenario)
    with pytest.raises(ValueError, match="cost-basis mismatch"):
        check_scenario(data, "greenfield", 2234.0)

    warnings = check_scenario(
        data,
        "greenfield",
        2234.0,
        allow_cost_basis_mismatch=True,
    )
    assert len(warnings) == 1
    assert "4 x 300 MWe" in warnings[0]


def test_rejects_uprate_cost_basis_by_default(post_csv):
    data = build_apex_input(post_csv)
    with pytest.raises(ValueError, match="cost-basis mismatch"):
        check_scenario(data, "uprate", 2234.0)

    warnings = check_scenario(
        data,
        "uprate",
        2234.0,
        allow_cost_basis_mismatch=True,
    )
    assert any("added capacity" in w for w in warnings)


def test_run_accert_without_source_checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "ACCERT_MAIN", tmp_path / "missing" / "Main.py")
    with pytest.raises(FileNotFoundError, match="--post-csv"):
        bridge.run_accert(tmp_path / "AP1000.son", tmp_path)


def test_bridge_finds_accert_main():
    assert bridge.ACCERT_MAIN == PROJECT_ROOT / "src" / "Main.py"
    assert bridge.ACCERT_MAIN.exists()

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

pytestmark = pytest.mark.workflow

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from apex_bridge import accert_overrides, build_apex_input, main, read_accert_occ


def _write_post_csv(path, occ_per_kw=7650.25, year=2025):
    pd.DataFrame([
        {
            "metric": "total_direct_cost",
            "value_escalated_dollar_per_kw": 4500.0,
            "escalated_dollar_year": year,
        },
        {
            "metric": "total_OCC",
            "value_escalated_dollar_per_kw": occ_per_kw,
            "escalated_dollar_year": year,
        },
    ]).to_csv(path, index=False)
    return path


def test_read_accert_occ(tmp_path):
    post_csv = _write_post_csv(tmp_path / "AP1000_post_test.csv")
    assert read_accert_occ(post_csv) == (7650.25, 2025)
    assert read_accert_occ(post_csv, "total_direct_cost") == (4500.0, 2025)


def test_read_accert_occ_missing_metric(tmp_path):
    post_csv = _write_post_csv(tmp_path / "AP1000_post_test.csv")
    with pytest.raises(ValueError, match="owner_cost"):
        read_accert_occ(post_csv, "owner_cost")


def test_read_accert_occ_without_power(tmp_path):
    post_csv = _write_post_csv(tmp_path / "AP1000_post_test.csv", occ_per_kw=float("nan"))
    with pytest.raises(ValueError, match="Electric power"):
        read_accert_occ(post_csv)


def test_overrides_reject_other_dollar_year(tmp_path):
    post_csv = _write_post_csv(tmp_path / "AP1000_post_test.csv", year=2024)
    with pytest.raises(ValueError, match="2024 dollars"):
        accert_overrides(post_csv)


def test_build_apex_input_keeps_scenario_and_other_overrides(tmp_path):
    post_csv = _write_post_csv(tmp_path / "AP1000_post_test.csv")
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps({
        "technical": {"unit_capacity_mwe": 1117.0, "n_units": 2},
        "overrides": {"fom": [True, 150.0], "occ": [False, 0.0]},
    }))

    data = build_apex_input(post_csv, scenario)

    assert data["technical"] == {"unit_capacity_mwe": 1117.0, "n_units": 2}
    assert data["overrides"]["occ"] == [True, 7650.25]
    assert data["overrides"]["fom"] == [True, 150.0]
    assert data["overrides"]["source_label"] == "ACCERT"


def test_cli_writes_apex_input(tmp_path, capsys):
    post_csv = _write_post_csv(tmp_path / "AP1000_post_test.csv")
    out = tmp_path / "apex_input.json"

    assert main(["--post-csv", str(post_csv), "-o", str(out)]) == 0

    assert json.loads(out.read_text())["overrides"]["occ"] == [True, 7650.25]
    assert "7,650.25 $/kWe" in capsys.readouterr().out


def test_apex_uses_accert_occ(tmp_path):
    pytest.importorskip("xlsxwriter")
    from apex_bridge import import_apex, run_apex

    import_apex()
    from apex.io.config import scenario_from_dict
    import apex

    post_csv = _write_post_csv(tmp_path / "AP1000_post_test.csv")
    scenario = PROJECT_ROOT / "tutorial" / "apex" / "AP1000.apex.json"
    data = build_apex_input(post_csv, scenario)

    coupled = run_apex(data, "greenfield")
    baseline = apex.run_greenfield(
        scenario_from_dict(json.loads(scenario.read_text()), scenario="greenfield")
    )

    assert coupled.occ_1st_unit_per_kwe == pytest.approx(7650.25)
    assert coupled.modes.mode1_lcoe_std > 0
    assert coupled.modes.mode1_lcoe_std != pytest.approx(baseline.modes.mode1_lcoe_std)

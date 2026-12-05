"""Workbook labels, number formats and option plumbing."""
from __future__ import annotations

import openpyxl
import pytest

import apex
from apex.reliability import ReliabilityInputs
from apex.reliability import calculator as calc
from apex.reliability.report import ReliabilityReportOptions


def secondary(**kw) -> ReliabilityInputs:
    base = dict(nuclear_role="Secondary", peak_demand_mw=1000, reactor_size_mw=100,
                grid_import_capacity_mw=300, diesel_total_capacity_mw=100,
                target_reliability=0.999820, grid_reliability=0.999985)
    base.update(kw)
    return ReliabilityInputs(**base)


def summary_cells(ws) -> dict:
    """Map column-A label -> column-B cell.

    Asserts labels are unique, so a duplicate can never silently shadow the
    cell under test.
    """
    labels = [ws.cell(row=r, column=1).value
              for r in range(1, ws.max_row + 1)
              if isinstance(ws.cell(row=r, column=1).value, str)]
    duplicates = sorted({x for x in labels if labels.count(x) > 1})
    assert not duplicates, f"duplicate Summary labels: {duplicates}"
    return {ws.cell(row=r, column=1).value: ws.cell(row=r, column=2)
            for r in range(1, ws.max_row + 1)
            if isinstance(ws.cell(row=r, column=1).value, str)}


def build(tmp_path, inp, **opt_kw):
    out = tmp_path / "rel.xlsx"
    options = ReliabilityReportOptions(**opt_kw) if opt_kw else None
    apex.run_reliability(inp, out_path=str(out), options=options)
    return openpyxl.load_workbook(out)


def test_sheet_names_unchanged(tmp_path):
    assert build(tmp_path, secondary()).sheetnames == ["Summary", "Monthly Profile"]


def test_summary_contains_role_and_recommendation_results(tmp_path):
    cells = summary_cells(build(tmp_path, secondary())["Summary"])
    assert cells["Nuclear Role"].value == "Secondary"
    assert cells["Recommendation Basis"].value == "legacy_mature"
    for label in ["Base Units Needed (Load)",
                  "Assessed System Reliability (Base Units)",
                  "Recommended Total Units",
                  "Assessed System Reliability (Recommended Total Units)"]:
        assert label in cells


def test_summary_uses_high_precision_target_formats(tmp_path):
    cells = summary_cells(build(tmp_path, secondary())["Summary"])
    assert cells["Target Reliability"].number_format == "0.00000%"
    assert cells["Grid Reliability"].number_format == "0.00000%"
    assert cells["Assessed System Reliability (Base Units)"].number_format \
        == "0.0000000%"


def test_diesel_label_is_role_correct(tmp_path):
    sec = summary_cells(build(tmp_path, secondary())["Summary"])
    assert "Diesel Unavailability (Continuous Duty)" in sec
    pri = summary_cells(build(tmp_path, ReliabilityInputs())["Summary"])
    assert "Diesel Fail to Start (Standby Duty)" in pri


def test_base_reliability_matches_legacy_reserve_zero(tmp_path):
    inp = secondary(refueling_duration_months=1)
    cells = summary_cells(build(tmp_path, inp)["Summary"])
    total = calc.scenario_total_units(inp, 0)
    expected = calc.scenario_reliability(inp, total, "legacy_mature")
    assert cells["Assessed System Reliability (Base Units)"].value \
        == pytest.approx(expected)


def test_recommended_values_match_legacy_mature_scenario(tmp_path):
    inp = secondary(refueling_duration_months=1)
    cells = summary_cells(
        build(tmp_path, inp, recommendation_basis="legacy_mature")["Summary"])
    expected = calc.recommended_configuration(inp, basis="legacy_mature")
    assert expected is not None
    assert cells["Recommended Total Units"].value == expected.total_units
    assert cells["Recommended Active Units (per Basis)"].value \
        == expected.active_units
    assert cells["Assessed System Reliability (Recommended Total Units)"].value \
        == pytest.approx(expected.reliability)


def test_recommended_labels_present_when_target_unreachable(tmp_path):
    """Schema is stable: the same labels appear with N/A placeholders."""
    inp = secondary(target_reliability=0.5, nuc_forced_outage_rate=1.0,
                    grid_reliability=0.0, diesel_fail_to_start=1.0)
    cells = summary_cells(build(tmp_path, inp)["Summary"])
    for label in ["Reserve Units (Recommended)",
                  "Recommended Total Units",
                  "Recommended Active Units (per Basis)",
                  "Assessed System Reliability (Recommended Total Units)",
                  "P(System Failure) (Recommended Total Units)",
                  "Worst Month # (Recommended Total Units)",
                  "Worst-Month Reliability (Recommended Total Units)"]:
        assert label in cells
    assert cells["Reserve Units (Recommended)"].value == "N/A"
    assert "TARGET NOT MET" in cells["Recommended Total Units"].value


def test_selected_fleet_block_appears_only_with_total_units(tmp_path):
    inp = secondary()
    plain = summary_cells(build(tmp_path, inp)["Summary"])
    assert "Selected Fleet Total Units" not in plain

    cells = summary_cells(build(tmp_path, inp, total_units=9)["Summary"])
    assert cells["Selected Fleet Total Units"].value == 9
    expected = calc.scenario_reliability(inp, 9, "legacy_mature")
    assert cells["Assessed System Reliability (Selected Fleet)"].value \
        == pytest.approx(expected)


def test_total_units_option_drives_monthly_profile(tmp_path):
    ws = build(tmp_path, secondary(), total_units=9)["Monthly Profile"]
    assert ws.cell(row=ws.max_row, column=2).value == 9   # Commissioned Units


def test_monthly_profile_has_refueling_columns(tmp_path):
    ws = build(tmp_path, secondary(refueling_duration_months=1))["Monthly Profile"]
    assert [ws.cell(row=1, column=c).value for c in range(1, 6)] == [
        "Month", "Commissioned Units", "Refueling Units",
        "Active Units", "Assessed Reliability"]


@pytest.mark.parametrize("kwargs", [
    {"total_units": -1},
    {"max_reserves": -1},
    {"recommendation_basis": "invalid"},
])
def test_invalid_report_options_rejected(kwargs):
    with pytest.raises(ValueError):
        ReliabilityReportOptions(**kwargs)
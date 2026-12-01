"""Reliability module tests: workbook builds, and the numeric model behaves
sensibly (reliabilities in [0,1], monotone in fleet size, monthly ramp)."""

from __future__ import annotations

import openpyxl

import apex
from apex.reliability import ReliabilityInputs
from apex.reliability import calculator as calc


def test_reliability_workbook_builds(tmp_path):
    out = tmp_path / "rel.xlsx"
    path = apex.run_reliability(ReliabilityInputs(), out_path=str(out))
    assert out.exists() and path == str(out)
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Summary", "Monthly Profile"]


def test_reliability_in_unit_interval():
    r = calc.system_reliability(ReliabilityInputs())
    assert 0.0 <= r <= 1.0


def test_more_backup_raises_reliability():
    low = calc.system_reliability(ReliabilityInputs(diesel_total_capacity_mw=0,
                                                    grid_import_capacity_mw=0))
    high = calc.system_reliability(ReliabilityInputs(diesel_total_capacity_mw=300,
                                                     grid_import_capacity_mw=500))
    assert high >= low


def test_monthly_profile_ramps_to_full_fleet():
    inp = ReliabilityInputs(peak_demand_mw=1000, reactor_size_mw=100,
                            project_duration_years=20)
    active = calc.active_units_by_month(inp)
    assert active[0] >= 0
    assert active[-1] == inp.num_units()      # fully commissioned by project end
    assert active == sorted(active)           # monotone non-decreasing

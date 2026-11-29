"""Legacy workbook generator: Secondary formula branch and cross-sheet refs.

The generator lives inside the package (apex/excel/legacy/reliability.py) but
builds a workbook as an IMPORT-TIME side effect.  It is therefore loaded here
under a throwaway module name with APEX_RELIABILITY_OUT redirected into
tmp_path, so the test never writes into the repository or the install tree.
"""
from __future__ import annotations

import importlib.resources as resources
import importlib.util
import sys
from pathlib import Path
from typing import NamedTuple

import openpyxl
import pytest

#: Package holding the vendored generator.  Resolving through the package
#: rather than Path(__file__).parents[N] keeps this test independent of both
#: the test directory depth and the working directory.
LEGACY_PACKAGE = "apex.excel.legacy"
LEGACY_MODULE_FILE = "reliability.py"


def _legacy_script_path() -> Path:
    """Absolute path to the vendored legacy generator."""
    # Imports apex.excel.legacy (the package __init__), NOT the side-effecting
    # reliability submodule.
    path = Path(str(resources.files(LEGACY_PACKAGE) / LEGACY_MODULE_FILE))
    assert path.is_file(), f"Legacy script not found: {path}"
    return path


class LegacyBuild(NamedTuple):
    module: object
    path: Path


@pytest.fixture()
def legacy(tmp_path, monkeypatch) -> LegacyBuild:
    """Execute the legacy generator in an isolated output location.

    The script builds a workbook at import time and honors APEX_RELIABILITY_OUT,
    so redirect it into tmp_path and restore the environment and sys.modules
    afterwards.  A throwaway module name avoids colliding with, or poisoning
    the import cache for, apex.excel.legacy.reliability itself.
    """
    script_path = _legacy_script_path()

    out = tmp_path / "legacy.xlsx"
    monkeypatch.setenv("APEX_RELIABILITY_OUT", str(out))

    spec = importlib.util.spec_from_file_location(
        "legacy_reliability_test_module", script_path)
    assert spec is not None and spec.loader is not None

    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)

    assert out.exists(), (
        "The legacy generator did not honor APEX_RELIABILITY_OUT; check that "
        "the module still reads it at import time."
    )
    return LegacyBuild(module=module, path=out)


def test_legacy_script_is_packaged():
    """Guard the move: the generator must ship inside apex.excel.legacy."""
    assert _legacy_script_path().name == LEGACY_MODULE_FILE


def test_secondary_formula_tests_all_four_supply_states(legacy):
    formula = legacy.module.build_secondary_backup_formula(
        "D5", "E5", "$B$5", "$B$9", "$B$3", "$B$10", "$B$11", "$B$8")
    assert formula.startswith("=SUMPRODUCT(")
    assert "BINOMDIST" in formula
    assert formula.count("$B$4") == 4   # every state compared with demand


def test_role_switch_returns_na_for_unknown_role(legacy):
    formula = legacy.module.build_role_aware_backup_formula(
        role_ref="$B$16", active_units_ref="D5", base_needed_ref="E5",
        size_ref="$B$5", grid_cap_ref="$B$9", grid_rel_ref="$B$3",
        dies_cap_ref="$B$10", dies_fail_ref="$B$11", nuc_for_ref="$B$8")
    assert formula.startswith('=IF($B$16="Primary"')
    assert 'IF($B$16="Secondary"' in formula
    assert "NA()" in formula            # never silently 0 -> 100% reliability


def test_role_wrapper_accepts_demand_ref(legacy):
    """demand_ref must reach only the Secondary builder (regression guard)."""
    formula = legacy.module.build_role_aware_backup_formula(
        role_ref="Summary!$B$16", active_units_ref="D2",
        base_needed_ref="Summary!$B$20", size_ref="Summary!$B$5",
        grid_cap_ref="Summary!$B$9", grid_rel_ref="Summary!$B$3",
        dies_cap_ref="Summary!$B$10", dies_fail_ref="Summary!$B$11",
        nuc_for_ref="Summary!$B$8", demand_ref="Summary!$B$4")
    assert "Summary!$B$4" in formula


def test_reliability_wrapper_emits_the_failure_formula_once(legacy):
    formula = legacy.module.build_role_aware_reliability_formula(
        active_units_ref="D5", base_needed_ref="E5", size_ref="$B$5",
        grid_cap_ref="$B$9", grid_rel_ref="$B$3", dies_cap_ref="$B$10",
        dies_fail_ref="$B$11", nuc_for_ref="$B$8")
    assert formula.startswith("=1-(")
    assert "ISNA" not in formula
    assert formula.count("BINOMDIST") == 2   # one Primary + one Secondary branch


def test_availability_profile_qualifies_summary_sheet_refs(legacy):
    """On Availability_Profile a bare $B$16 / $B$4 would hit the Year column."""
    wb = openpyxl.load_workbook(legacy.path, data_only=False)
    formula = wb["Availability_Profile"]["F2"].value   # Res 0 Rel
    assert "Summary!$B$16" in formula
    assert "Summary!$B$4" in formula

def test_legacy_active_unit_formulas_are_clamped(legacy):
    """Active-unit formulas cannot produce negative unit counts."""
    wb = openpyxl.load_workbook(legacy.path, data_only=False)
    ws = wb["Summary"]

    for address in ("F24", "G24", "H24"):
        formula = ws[address].value
        assert isinstance(formula, str)
        assert "MAX(0" in formula.replace(" ", "")

    for row in range(33, 39):
        formula = ws[f"D{row}"].value
        assert isinstance(formula, str)
        assert "MAX(0" in formula.replace(" ", "")

    for row in range(53, 59):
        formula = ws[f"D{row}"].value
        assert isinstance(formula, str)
        assert "MAX(0" in formula.replace(" ", "")
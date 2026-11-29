"""Excel-mode tests: the full combined workbook and the full reliability workbook
build and contain the expected sheets (matching the original spreadsheet tools)."""

from __future__ import annotations

import re
import zipfile

import openpyxl
import pytest

import apex
from apex import excel


def test_combined_workbook_has_all_scenario_sheets(tmp_path):
    out = tmp_path / "APEX_Combined.xlsx"
    apex.build_combined_excel(str(out))
    assert out.exists()
    names = openpyxl.load_workbook(out).sheetnames
    assert "APEX_ACCERT_Interface" in names
    for prefix in ("Greenfield - PPA", "C2N - PPA", "Uprate - PPA"):
        assert prefix in names
    # Uprate contributes the four phased DCF sheets.
    for s in ("Uprate - DCF_1U", "Uprate - DCF_2U", "Uprate - DCF_3U", "Uprate - DCF_All"):
        assert s in names


def test_reliability_full_workbook_builds(tmp_path):
    out = tmp_path / "Reliability.xlsx"
    apex.build_reliability_excel(str(out))
    assert out.exists()
    names = openpyxl.load_workbook(out).sheetnames
    assert "Summary" in names


def test_individual_scenario_workbooks_build(tmp_path):
    gf = tmp_path / "gf.xlsx"
    excel.build_greenfield_workbook(str(gf))
    assert "Cash Flow DCF" in openpyxl.load_workbook(gf).sheetnames
    up = tmp_path / "up.xlsx"
    excel.build_uprate_workbook(str(up))
    up_names = openpyxl.load_workbook(up).sheetnames
    assert "DCF_All" in up_names        # uprate's phased DCF sheets present


@pytest.mark.parametrize(
    "builder",
    [
        excel.build_greenfield_workbook,
        excel.build_c2n_workbook,
        excel.build_uprate_workbook,
    ],
)
def test_excel_builders_consume_external_overrides(tmp_path, builder):
    """Every standalone scenario workbook consumes all cost overrides."""
    out = tmp_path / "scenario.xlsx"
    builder(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)
    formulas = "\n".join(
        cell.value
        for worksheet in workbook.worksheets
        for row in worksheet.iter_rows()
        for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=")
    )

    expected = {
        "EXT_OCC_ENABLED",
        "EXT_OCC_VALUE",
        "EXT_FOM_ENABLED",
        "EXT_FOM_VALUE",
        "EXT_VOM_ENABLED",
        "EXT_VOM_VALUE",
        "EXT_FUEL_ENABLED",
        "EXT_FUEL_VALUE",
        "EXT_GCC_ENABLED",
        "EXT_GCC_VALUE",
    }

    missing = sorted(name for name in expected if name not in formulas)
    assert not missing, f"Defined overrides not consumed: {missing}"

@pytest.mark.parametrize(
    "builder",
    [
        excel.build_greenfield_workbook,
        excel.build_c2n_workbook,
        excel.build_uprate_workbook,
    ],
)

def test_phased_ptc_decomposition_uses_dcf_cash_flows(
    tmp_path,
    builder,
):
    """Phased PTC decomposition uses the DCF PTC cash-flow row."""
    out = tmp_path / "scenario.xlsx"
    builder(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)
    ws = workbook["PPA Calculator"]

    # PTC decomposition cells and their mode-specific denominators:
    # AN7  = Mode 1 phased / total generation
    # AN9  = Mode 2 phased / contracted generation
    # AN11 = Mode 3 phased / data-center consumption
    expected_denominators = {
        "AN7": ("$C$22", "$DB$22"),
        "AN9": ("$C$83", "$DB$83"),
        "AN11": ("$C$86", "$DB$86"),
    }

    for address, (range_start, range_end) in expected_denominators.items():
        formula = ws[address].value

        assert isinstance(formula, str), (
            f"{builder.__name__} {address} is not a formula: {formula!r}"
        )
        assert formula.startswith("=")
        assert "NPV" in formula

        # Numerator must use the DCF PTC revenue row.
        assert "$C$17" in formula
        assert "$DB$17" in formula

        # Denominator must match the pricing mode.
        assert range_start in formula
        assert range_end in formula

    # AN13 is Mode 4 phased. It blends the standard Mankala PTC
    # component with the Mode 1 phased PTC component in AN7.
    mode4_formula = ws["AN13"].value

    assert isinstance(mode4_formula, str), (
        f"{builder.__name__} AN13 is not a formula: {mode4_formula!r}"
    )
    assert mode4_formula.startswith("=")
    assert "AN7" in mode4_formula


def test_combined_workbook_rewrites_ptc_decomposition_references(tmp_path):
    """Combined PTC formulas must reference the renamed scenario sheets."""
    out = tmp_path / "combined.xlsx"
    apex.build_combined_excel(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)

    expected_sheets = {
        "Greenfield - PPA": "Greenfield - DCF",
        "C2N - PPA": "C2N - DCF",
    }

    for calculator_sheet, dcf_sheet in expected_sheets.items():
        for address in ("AN7", "AN9", "AN11"):
            formula = workbook[calculator_sheet][address].value

            assert isinstance(formula, str)
            assert dcf_sheet in formula
            assert "'Cash Flow DCF'" not in formula
            assert "'PPA Calculator'" not in formula

    # Uprate uses dynamic INDIRECT references to the strategy DCF sheets.
    uprate_formula = workbook["Uprate - PPA"]["AN7"].value
    assert isinstance(uprate_formula, str)
    assert "Uprate - DCF_1U" in uprate_formula
    assert "Uprate - DCF_2U" in uprate_formula
    assert "Uprate - DCF_3U" in uprate_formula
    assert "Uprate - DCF_All" in uprate_formula
    assert '"DCF_1U"' not in uprate_formula
    assert "'PPA Calculator'" not in uprate_formula

def test_uprate_strategy_dcfs_use_strategy_specific_occ(tmp_path):
    """Each dedicated Uprate DCF uses its strategy's OCC category."""
    out = tmp_path / "uprate.xlsx"
    excel.build_uprate_workbook(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)
    ppa = workbook["PPA Calculator"]

    occ_row = next(
        row
        for row in range(1, ppa.max_row + 1)
        if ppa.cell(row=row, column=1).value
        == "OCC Base (USD2025/kWe)"
    )

    expected = {
        "DCF_1U": f"'PPA Calculator'!B{occ_row}",
        "DCF_2U": f"'PPA Calculator'!C{occ_row}",
        "DCF_3U": f"'PPA Calculator'!D{occ_row}",
        "DCF_All": f"'PPA Calculator'!E{occ_row}",
    }


    for sheet_name, expected_ref in expected.items():
        formula = workbook[sheet_name]["B29"].value

        assert isinstance(formula, str)
        assert formula.startswith("=")
        assert "EXT_OCC_ENABLED" in formula
        assert "EXT_OCC_VALUE" in formula
        assert expected_ref in formula
        assert "! " not in formula
        assert ": $" not in formula

def test_uprate_dcf_unit_matrix_uses_rows_29_through_78(tmp_path):
    """The 50-unit Uprate DCF matrix aligns with all referenced ranges."""
    out = tmp_path / "uprate.xlsx"
    excel.build_uprate_workbook(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)

    for sheet_name in ("DCF_1U", "DCF_2U", "DCF_3U", "DCF_All"):
        worksheet = workbook[sheet_name]

        assert isinstance(worksheet["A29"].value, str)
        assert isinstance(worksheet["B29"].value, str)
        assert isinstance(worksheet["A78"].value, str)
        assert isinstance(worksheet["B78"].value, str)

        assert worksheet["A79"].value is None
        assert worksheet["B79"].value is None


@pytest.mark.parametrize(
    ("builder", "filename"),
    [
        (excel.build_greenfield_workbook, "greenfield.xlsx"),
        (excel.build_c2n_workbook, "c2n.xlsx"),
    ],
)
def test_standard_dcf_unit_matrix_uses_rows_29_through_78(
    tmp_path,
    builder,
    filename,
):
    """Greenfield and C2N DCF unit matrices align with referenced ranges."""
    out = tmp_path / filename
    builder(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)
    worksheet = workbook["Cash Flow DCF"]

    for address in ("A29", "B29", "A78", "B78"):
        value = worksheet[address].value
        assert isinstance(value, str), (
            f"{filename}: {address} is not a formula: {value!r}"
        )
        assert value.startswith("=")

    assert worksheet["A79"].value is None
    assert worksheet["B79"].value is None

def test_combined_workbook_contains_no_malformed_formula_spacing(tmp_path):
    out = tmp_path / "combined.xlsx"
    apex.build_combined_excel(str(out))

    bad = []
    function_pattern = re.compile(
        r"\b(?:IF|IFERROR|OR|AND|NPV|INDIRECT|SUMPRODUCT|SUM|MIN|MAX|"
        r"PMT|LOG|ROUNDUP|INT|CHOOSE|ROW|MOD|INDEX|MATCH|ISNUMBER|"
        r"CEILING|BINOMDIST|NA)\s+\("
    )

    with zipfile.ZipFile(out) as archive:
        for name in archive.namelist():
            if not (
                name.startswith("xl/worksheets/")
                or name.startswith("xl/charts/")
            ):
                continue

            text = archive.read(name).decode("utf-8")

            if function_pattern.search(text):
                bad.append((name, "function spacing"))
            if re.search(r"!\s+\$?[A-Z]{1,3}\$?\d", text):
                bad.append((name, "sheet-reference spacing"))
            if re.search(r":\s+\$?[A-Z]{1,3}\$?\d", text):
                bad.append((name, "range spacing"))

    assert not bad, bad

def test_combined_workbook_contains_no_stale_sheet_references(tmp_path):
    out = tmp_path / "combined.xlsx"
    apex.build_combined_excel(str(out))

    old_refs = (
        "'PPA Calculator'!",
        "'Cash Flow DCF'!",
        "'DCF_1U'!",
        "'DCF_2U'!",
        "'DCF_3U'!",
        "'DCF_All'!",
    )

    bad = []

    with zipfile.ZipFile(out) as archive:
        for name in archive.namelist():
            if not (
                name.startswith("xl/charts/")
                or name.startswith("xl/worksheets/")
            ):
                continue

            text = archive.read(name).decode("utf-8")

            for old_ref in old_refs:
                if old_ref in text:
                    bad.append((name, old_ref))

    assert not bad, bad[:30]

def test_uprate_strategy_table_uses_usd2025_om_values(tmp_path):
    out = tmp_path / "uprate.xlsx"
    excel.build_uprate_workbook(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)
    worksheet = workbook["PPA Calculator"]

    row_by_label = {}

    for row in range(1, worksheet.max_row + 1):
        label = worksheet.cell(row=row, column=1).value
        if label in {
            "Estimated Site O&M (USD2025/MWh) [Cap-Weighted]",
            "VOM (USD2025/MWh)",
            "Fuel (USD2025/MWh) [Adjusted]",
        }:
            row_by_label[label] = row

    site_om_row = row_by_label[
        "Estimated Site O&M (USD2025/MWh) [Cap-Weighted]"
    ]
    vom_row = row_by_label["VOM (USD2025/MWh)"]
    fuel_row = row_by_label["Fuel (USD2025/MWh) [Adjusted]"]

    for column in range(2, 6):
        site_om = worksheet.cell(site_om_row, column).value
        vom = worksheet.cell(vom_row, column).value
        fuel = worksheet.cell(fuel_row, column).value

        assert isinstance(site_om, str)
        assert isinstance(vom, str)
        assert isinstance(fuel, str)

        assert "1.1*181" in site_om.replace(" ", "")
        assert "2.80*1.1" in vom.replace(" ", "")
        assert "10.30*1.1" in fuel.replace(" ", "")


@pytest.mark.parametrize(
    "builder",
    [
        excel.build_greenfield_workbook,
        excel.build_c2n_workbook,
        excel.build_uprate_workbook,
    ],
)
def test_mode3_uses_signed_settlement_labels(tmp_path, builder):
    """Mode 3 rows use signed-settlement labels, not the old export-only ones.

    The Mode 3 generation/consumption balance can be negative (grid backup cost),
    so the user-visible labels must not imply an export-only, positive quantity.
    Substring checks are used because the USD vs USD2025 workbooks differ slightly.
    """
    out = tmp_path / "scenario.xlsx"
    builder(str(out))

    workbook = openpyxl.load_workbook(out, data_only=False)
    labels = {
        cell.value
        for worksheet in workbook.worksheets
        for row in worksheet.iter_rows()
        for cell in row
        if isinstance(cell.value, str)
    }

    assert "Gen/DC Balance (MWh, signed)" in labels
    assert any("Wholesale Settlement" in value for value in labels)
    assert any("Export/Backup Settlement" in value for value in labels)
    assert any("Grid Settlement" in value for value in labels)

    obsolete = (
        "Export Volume (MWh)",
        "Export Revenue Credit",
        "Export Rev M3",
        "PPA Export Rev M3 (Positive)",
    )
    present_obsolete = sorted(
        old for value in labels for old in obsolete if old in value
    )
    assert not present_obsolete, f"Obsolete export labels present: {present_obsolete}"


"""Write concise numeric result workbooks.

This module writes resolved inputs, pricing results, and selected intermediate
metrics. Full formula-driven workbooks are generated separately by
``apex.excel``.
"""

from __future__ import annotations

import xlsxwriter

from apex.io.inputs import ScenarioInput
from apex.io.results import ScenarioResult
from apex.reporting.formats import make_formats


def write_summary_workbook(inp: ScenarioInput, result: ScenarioResult,
                           kind: str, out_path: str) -> str:
    """Write a summary workbook for a computed scenario. Returns out_path."""
    wb = xlsxwriter.Workbook(out_path)
    fmt = make_formats(wb)
    ws = wb.add_worksheet("APEX Summary")
    ws.set_column("A:A", 42)
    ws.set_column("B:B", 18)
    ws.set_column("C:C", 10)

    r = 0
    ws.merge_range(r, 0, r, 2, f"APEX {kind.title()} - Results Summary", fmt["header"])
    r += 1

    # --- Resolved inputs ---
    ws.merge_range(r, 0, r, 2, "Resolved Inputs", fmt["subheader"])
    r += 1
    inputs_rows = [
        ("Unit capacity (MWe)", inp.technical.unit_capacity_mwe, ""),
        ("Number of units", inp.technical.n_units, ""),
        ("PPA duration (yr)", inp.technical.ppa_duration_yr, "yr"),
        ("Project life (yr)", inp.technical.project_life_yr, "yr"),
        ("Dollar year", inp.dollar_year, ""),
        ("Construction duration (yr)", inp.construction_duration_years, "yr"),
        ("Tax credit", inp.tax.credit_type, ""),
        ("ITC rate", inp.tax.itc_pct, "frac"),
        ("Residual value %", inp.resolved_residual_value_pct(), "frac"),
        ("DC peak load (MWe)", inp.resolved_dc_peak_load_mwe(), ""),
        ("COP", inp.cop, ""),
    ]
    for label, value, unit in inputs_rows:
        ws.write(r, 0, label, fmt["label"])
        ws.write(r, 1, value, fmt["input"] if not isinstance(value, float) else fmt["num"])
        ws.write(r, 2, unit)
        r += 1

    # --- Key metrics ---
    ws.merge_range(r, 0, r, 2, "Key Capital / O&M Metrics", fmt["subheader"])
    r += 1
    metric_rows = [
        ("OCC 1st unit ($/kWe)", result.occ_1st_unit_per_kwe),
        ("TCI all-at-once ($/kWe)", result.tci_all_at_once_per_kwe),
        (
            "Effective average OCC ($/kWe)",
            result.effective_avg_occ_per_kwe,
        ),
        ("GCC ($/kWe)", result.gcc_per_kwe),
        ("Capacity factor", result.capacity_factor),
        ("Total capacity (MWe)", result.total_cap_mwe),
    ]
    for label, value in metric_rows:
        ws.write(r, 0, label, fmt["label"])
        ws.write(r, 1, value, fmt["currency"] if "$" in label else fmt["num"])
        r += 1

    # --- Pricing modes ---
    ws.merge_range(r, 0, r, 2, "Pricing ($/MWh)", fmt["subheader"])
    r += 1
    ws.write(r, 0, "Mode", fmt["label"])
    ws.write(r, 1, "Standard", fmt["label"])
    ws.write(r, 2, "Phased", fmt["label"])
    r += 1
    m = result.modes
    mode_rows = [
        ("Mode 1 - LCOE", m.mode1_lcoe_std, m.mode1_lcoe_phased),
        ("Mode 2 - Two-Part PPA", m.mode2_ppa_std, m.mode2_ppa_phased),
        ("Mode 3 - Shared-Risk PPA", m.mode3_ppa_std, m.mode3_ppa_phased),
        ("Mode 4 - Mankala PPA", m.mode4_ppa_std, m.mode4_ppa_phased),
    ]
    for label, std, phased in mode_rows:
        ws.write(r, 0, label, fmt["result"])
        ws.write(r, 1, std, fmt["currency"])
        ws.write(r, 2, phased, fmt["currency"])
        r += 1

    # --- Notes ---
    if result.notes:
        r += 1
        for note in result.notes:
            ws.merge_range(r, 0, r, 2, note, fmt["note"])
            r += 1

    wb.close()
    return out_path
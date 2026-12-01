"""APEX <-> ACCERT Interface sheet builder.

Convention:
  - EXT_OCC_VALUE, when EXT_OCC_ENABLED="Yes", supplies the USD2025
    first-unit (BOAK) OCC in $/kWe. It is not re-escalated by the Cost
    Vintage Multiplier; APEX continues to apply its configured batch
    learning curve and multi-unit bulk-savings factors to derive
    subsequent unit costs.
  - EXT_FOM_VALUE, when EXT_FOM_ENABLED="Yes", directly replaces
    Calculated Fixed O&M ($/kWe-yr). Estimated Total O&M ($/MWh) is
    reverse-calculated as EXT_FOM_VALUE / (8.760 * CF) + VOM for display
    consistency.
  - EXT_VOM_ENABLED, EXT_FUEL_ENABLED, and EXT_GCC_ENABLED directly
    replace their corresponding USD2025 cost cells.
  - EXT_XXX_ENABLED = "No" by default, so APEX internal formulas remain
    active when no ACCERT override is enabled.
"""

# Each entry is:
# (short_key, label, enable_default, value_default, units, notes)
INTERFACE_ROWS = [
    (
        "OCC",
        "OCC (first-unit/BOAK base)",
        "No",
        6000.0,
        "$/kWe",
        "First-unit/BOAK OCC from ACCERT (USD2025). Not re-escalated "
        "by the Cost Vintage Multiplier; batch learning and multi-unit "
        "savings remain active.",
    ),
    (
        "FOM",
        "Fixed O&M",
        "No",
        100.0,
        "$/kWe-yr",
        "Fixed O&M (annual, USD2025). Directly replaces Calculated "
        "Fixed O&M; Estimated Total O&M is reverse-calculated for "
        "display.",
    ),
    (
        "VOM",
        "Variable O&M",
        "No",
        3.0,
        "$/MWh",
        "Per-MWh variable O&M excluding fuel (USD2025).",
    ),
    (
        "FUEL",
        "Fuel",
        "No",
        10.0,
        "$/MWh",
        "Fuel cost per MWh generated (USD2025).",
    ),
    (
        "GCC",
        "Grid Connection Cost",
        "No",
        100.0,
        "$/kWe",
        "Site interconnection cost (USD2025); C2N brownfield often "
        "$0/kWe.",
    ),
    (
        "CONTINGENCY",
        "Contingency",
        "No",
        20.0,
        "%",
        "Informational only in this release; not applied to APEX "
        "capital-cost or pricing calculations.",
    ),
]


def _name_pair(short_key: str) -> tuple[str, str]:
    """Return the workbook-defined names associated with a schema key."""
    return (
        f"EXT_{short_key}_ENABLED",
        (
            f"EXT_{short_key}_VALUE"
            if short_key != "CONTINGENCY"
            else "EXT_CONTINGENCY_PCT"
        ),
    )


NAME_PAIRS = [_name_pair(row[0]) for row in INTERFACE_ROWS]


def add_interface_sheet(
    workbook,
    sheet_name="APEX_ACCERT_Interface",
    default_source="ACCERT v3.2 run 2026-07-23 config-XYZ",
):
    """Create the APEX–ACCERT interface sheet and workbook names."""
    header_fmt = workbook.add_format(
        {
            "bold": True,
            "bg_color": "#2E75B6",
            "font_color": "white",
            "border": 1,
            "align": "center",
            "valign": "vcenter",
            "text_wrap": True,
            "font_size": 11,
        }
    )
    subheader_fmt = workbook.add_format(
        {
            "bold": True,
            "bg_color": "#D9E1F2",
            "border": 1,
            "align": "center",
        }
    )
    param_fmt = workbook.add_format(
        {
            "bg_color": "#F2F2F2",
            "border": 1,
            "align": "left",
        }
    )
    toggle_fmt = workbook.add_format(
        {
            "bg_color": "#FFF2CC",
            "border": 1,
            "align": "center",
            "bold": True,
        }
    )
    value_fmt = workbook.add_format(
        {
            "bg_color": "#FFF2CC",
            "border": 1,
            "align": "center",
            "num_format": "#,##0.00",
        }
    )
    units_fmt = workbook.add_format(
        {
            "bg_color": "#F2F2F2",
            "border": 1,
            "align": "center",
            "italic": True,
        }
    )
    notes_fmt = workbook.add_format(
        {
            "bg_color": "#FFFFFF",
            "border": 1,
            "align": "left",
            "text_wrap": True,
            "font_size": 9,
        }
    )
    source_fmt = workbook.add_format(
        {
            "bg_color": "#E2EFDA",
            "border": 1,
            "align": "left",
            "italic": True,
        }
    )

    ws = workbook.add_worksheet(sheet_name)
    ws.set_column("A:A", 26)
    ws.set_column("B:B", 12)
    ws.set_column("C:C", 16)
    ws.set_column("D:D", 12)
    ws.set_column("E:E", 55)

    ws.merge_range(
        "A1:E1",
        "APEX <-> ACCERT Interface (external override inputs)",
        header_fmt,
    )
    ws.set_row(0, 22)

    guidance = (
        "This sheet defines the interface between APEX and ACCERT. "
        'Set the Enable? column to "Yes" to override the corresponding '
        "APEX-internal calculation with the External Value in USD2025. "
        'When EXT_OCC_ENABLED="Yes", EXT_OCC_VALUE serves as the '
        "first-unit (BOAK) base OCC while batch learning and multi-unit "
        'savings remain active. When EXT_FOM_ENABLED="Yes", '
        "EXT_FOM_VALUE directly replaces Fixed O&M and reverse-calculates "
        "Estimated Total O&M."
    )
    ws.merge_range("A2:E2", guidance, notes_fmt)
    ws.set_row(1, 40)

    ws.write("A4", "Parameter", subheader_fmt)
    ws.write("B4", "Enable?", subheader_fmt)
    ws.write("C4", "External Value", subheader_fmt)
    ws.write("D4", "Units", subheader_fmt)
    ws.write("E4", "Notes", subheader_fmt)

    cell_map = {}
    start_row = 5

    for index, row_definition in enumerate(INTERFACE_ROWS):
        (
            _key,
            label,
            enable_default,
            value_default,
            units,
            notes,
        ) = row_definition

        row = start_row + index
        enable_name, value_name = NAME_PAIRS[index]

        ws.write(f"A{row}", label, param_fmt)
        ws.write(f"B{row}", enable_default, toggle_fmt)
        ws.write(f"C{row}", value_default, value_fmt)
        ws.write(f"D{row}", units, units_fmt)
        ws.write(f"E{row}", notes, notes_fmt)

        ws.data_validation(
            f"B{row}",
            {
                "validate": "list",
                "source": ["Yes", "No"],
            },
        )
        ws.data_validation(
            f"C{row}",
            {
                "validate": "decimal",
                "criteria": ">=",
                "value": 0,
                "error_title": "Invalid External Value",
                "error_message": (
                    "External Value must be zero or positive."
                ),
            },
        )

        # These are workbook-scoped names. Formula references must use the
        # bare names, such as EXT_OCC_VALUE, without a sheet qualifier.
        workbook.define_name(
            enable_name,
            f"='{sheet_name}'!$B${row}",
        )
        workbook.define_name(
            value_name,
            f"='{sheet_name}'!$C${row}",
        )

        cell_map[enable_name] = ("B", row)
        cell_map[value_name] = ("C", row)

    source_row = start_row + len(INTERFACE_ROWS) + 1
    ws.merge_range(
        f"A{source_row}:B{source_row}",
        "External source (audit trail):",
        param_fmt,
    )
    ws.merge_range(
        f"C{source_row}:E{source_row}",
        default_source,
        source_fmt,
    )

    workbook.define_name(
        "EXT_SOURCE",
        f"='{sheet_name}'!$C${source_row}",
    )
    cell_map["EXT_SOURCE"] = ("C", source_row)

    return cell_map


def wrap_with_override(
    internal_formula,
    enable_name,
    value_name,
):
    """Return an IF-wrapped formula string."""
    body = internal_formula.lstrip("=")
    return f'=IF({enable_name}="Yes",{value_name},{body})'


def bypass_when_ext(
    enable_name,
    discount_expr,
    bypass_value="1",
):
    """Return a generic IF expression that bypasses a factor when enabled.

    This helper remains available for factors that should genuinely be
    bypassed. It must not be used for the external OCC learning or
    multi-unit-saving calculation.
    """
    body = discount_expr.lstrip("=")
    return f'IF({enable_name}="Yes",{bypass_value},{body})'
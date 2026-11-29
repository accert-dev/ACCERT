"""xlsxwriter cell-format palette, deduplicated from the legacy scripts.
The only dependency of the reporting layer is xlsxwriter itself."""

from __future__ import annotations

# Named format specs (color/style), applied via make_formats(workbook).
_PALETTE: dict[str, dict] = {
    "header": {"bold": True, "bg_color": "#4472C4", "font_color": "white",
               "border": 1, "align": "center", "valign": "vcenter"},
    "subheader": {"bold": True, "bg_color": "#8EAADB", "font_color": "white",
                  "border": 1},
    "label": {"bg_color": "#DCE6F1", "border": 1},
    "input": {"bg_color": "#FFFFCC", "border": 1},
    "calc": {"bg_color": "#F2F2F2", "border": 1},
    "result": {"bg_color": "#EBF1DE", "bold": True, "border": 1, "align": "center"},
    "rv": {"bg_color": "#FFF0D0", "border": 1, "border_color": "#FF8C00"},
    "note": {"italic": True, "font_size": 9, "text_wrap": True, "valign": "vcenter"},
    "currency": {"num_format": "$#,##0.00", "border": 1},
    "pct": {"num_format": "0.00%", "border": 1},
    "num": {"num_format": "#,##0", "border": 1},
}


def make_formats(workbook) -> dict:
    """Return {name: xlsxwriter.Format} for a workbook."""
    return {name: workbook.add_format(spec) for name, spec in _PALETTE.items()}

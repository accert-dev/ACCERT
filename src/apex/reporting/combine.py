"""Multi-scenario workbook merge.

The full combined workbook (Greenfield + C2N + Uprate + shared ACCERT interface
sheet, with live formulas and DCF sheets) is produced by apex.build_combined_excel
(apex/excel/). This thin wrapper exists for API symmetry and delegates there.
"""

from __future__ import annotations


def combine_workbooks(out_path: str) -> str:
    """Write the combined workbook to out_path and return the path.

    The combined builder always emits all three built-in scenarios (Greenfield +
    C2N + Uprate); there is no per-project selection."""
    from apex.excel import build_combined_workbook
    return build_combined_workbook(out_path)

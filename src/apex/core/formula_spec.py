"""Represent a spreadsheet formula and its optional numeric value.

FormulaSpec allows the equation layer to provide spreadsheet formulas to the
reporting layer without depending on xlsxwriter.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class FormulaSpec:
    cell: str                       # target cell, e.g. "B24"
    formula: str                    # Excel formula string, e.g. "=B17*B19+B18*B20"
    value: Optional[float] = None   # numeric result for the headless path
    fmt: Optional[str] = None       # named format key (see reporting/formats.py)
    comment: Optional[str] = None   # cell note shown to the user
    manual_ref: Optional[str] = None  # e.g. "Eq. wacc_op, manual §finance"

    def with_value(self, v: float) -> "FormulaSpec":
        """Return a copy carrying a computed numeric value (dataclass is frozen)."""
        return FormulaSpec(
            cell=self.cell, formula=self.formula, value=v,
            fmt=self.fmt, comment=self.comment, manual_ref=self.manual_ref,
        )

"""Excel-mode outputs: full, formula-live workbooks identical to the original
spreadsheet tools.

Two artifacts, matching what the original tools produced:

  build_combined_workbook(out_path)
      One workbook containing the Greenfield, C2N, and Uprate calculators plus
      their DCF sheets and the shared ACCERT interface sheet (the output of the
      original combine step).

  build_reliability_workbook(out_path)
      The standalone multi-unit reliability workbook (the output of the original
      reliability calculator).

These wrap vendored copies of the original builders in apex/excel/legacy/, so the
generated workbooks keep live Excel formulas, charts, and the full DCF sheets.
The clean numeric engine (apex.core / apex.scenarios) is separate and is what
ACCERT couples to; this module is for users who want the full spreadsheet.
"""

from __future__ import annotations

import os
import runpy
from pathlib import Path

_LEGACY_DIR = Path(__file__).resolve().parent / "legacy"


def build_combined_workbook(out_path: str) -> str:
    """Write the combined Greenfield + C2N + Uprate workbook to out_path."""
    from apex.excel.legacy import combine
    return combine.build(out_path)


def _build_single(module, fn_name: str, out_path: str) -> str:
    """Run a vendored single-scenario builder, directing its workbook to out_path.

    The builders open xlsxwriter.Workbook(<hardcoded name>); patch the module's
    xlsxwriter.Workbook to a factory that always targets out_path, run the builder,
    then restore."""
    import xlsxwriter as _xlsx
    original = module.xlsxwriter

    class _Factory:
        Workbook = staticmethod(lambda _p=None, *a, **k: _xlsx.Workbook(out_path, *a, **k))

        def __getattr__(self, name):
            return getattr(original, name)

    module.xlsxwriter = _Factory()
    try:
        getattr(module, fn_name)()
    finally:
        module.xlsxwriter = original
    return out_path


def build_greenfield_workbook(out_path: str) -> str:
    """Full standalone Greenfield workbook (PPA Calculator + Cash Flow DCF)."""
    from apex.excel.legacy import greenfield
    return _build_single(greenfield, "create_ppa_tool", out_path)


def build_c2n_workbook(out_path: str) -> str:
    """Full standalone C2N workbook."""
    from apex.excel.legacy import c2n
    return _build_single(c2n, "create_ppa_tool", out_path)


def build_uprate_workbook(out_path: str) -> str:
    """Full standalone Uprate workbook (base DCF + phased DCF_1U/2U/3U/All)."""
    from apex.excel.legacy import uprate
    return _build_single(uprate, "create_uprate", out_path)


def build_reliability_workbook(out_path: str) -> str:
    """Write the full standalone reliability workbook to out_path.

    The vendored reliability builder executes at module scope and reads its
    output path from APEX_RELIABILITY_OUT; run it fresh each call via runpy so
    repeated calls with different paths work."""
    prev = os.environ.get("APEX_RELIABILITY_OUT")
    os.environ["APEX_RELIABILITY_OUT"] = out_path
    try:
        runpy.run_path(str(_LEGACY_DIR / "reliability.py"), run_name="_apex_reliability")
    finally:
        if prev is None:
            os.environ.pop("APEX_RELIABILITY_OUT", None)
        else:
            os.environ["APEX_RELIABILITY_OUT"] = prev
    return out_path


__all__ = [
    "build_combined_workbook",
    "build_reliability_workbook",
    "build_greenfield_workbook",
    "build_c2n_workbook",
    "build_uprate_workbook",
]

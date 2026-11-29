"""
Combine the Greenfield, C2N, and Uprate builders into a SINGLE Excel workbook.

What this does:
  - Runs all three scenario builders into one workbook, prefixing each scenario's
    sheets (e.g. "Greenfield - PPA", "C2N - DCF", "Uprate - DCF_1U").
  - Shares a single "APEX_ACCERT_Interface" sheet across all three scenarios. The
    first scenario creates the sheet and its workbook-scoped defined names
    (EXT_OCC_ENABLED, EXT_FOM_ENABLED, ...); the others reuse it, so every
    scenario's formulas resolve the same EXT_* names.
  - Uprate OCC source (APEX default vs INL 2025) is a runtime selector inside the
    resulting workbook, so no separate INL sheet group is needed.

Output: apex_combined_v0.xlsx with sheets:
  APEX_ACCERT_Interface           (shared)
  Greenfield - PPA
  Greenfield - DCF
  C2N - PPA
  C2N - DCF
  Uprate - PPA
  Uprate - DCF
  Uprate - DCF_1U
  Uprate - DCF_2U
  Uprate - DCF_3U
  Uprate - DCF_All

The three source scripts each build their own workbook with hardcoded
sheet names ("PPA Calculator", "Cash Flow DCF", "DCF_1U", ...). Running
them side-by-side into one workbook would collide on those names AND
leave hardcoded sheet references in formulas pointing at the wrong
sheet. This combiner does NOT modify the original scripts. It monkey-
patches each module's reference to xlsxwriter.Workbook so every
workbook constructor returns a proxy that:
  1) Routes every add_worksheet() call to ONE shared real workbook,
     renaming the sheet with a project prefix (except the shared
     interface sheet, which keeps its original name).
  2) Wraps the returned worksheet and rewrites sheet-name references
     in any formula / chart-series string written through it.
  3) Makes workbook.close() a no-op (the combiner closes the real
     workbook once at the end).
"""

import re
import xlsxwriter

from apex.excel.legacy import greenfield as gf_mod
from apex.excel.legacy import c2n as c2n_mod
from apex.excel.legacy import uprate as up_mod


OUTPUT_FILENAME = "apex_combined_v0.xlsx"

# The ACCERT interface sheet is shared across all project sheet-groups.
# All three scenario builders import add_interface_sheet as a module-level name;
# by including this mapping in each project's renames dict (with the same
# target on both sides) the proxy leaves the sheet name unprefixed, so
# workbook-scoped defined names such as EXT_OCC_ENABLED resolve for every
# project's formulas.
INTERFACE_SHEET = "APEX_ACCERT_Interface"


def _rewrite_formula(s, renames):
    """Rewrite sheet-name references inside a formula/range string."""
    if not isinstance(s, str):
        return s

    for old, new in renames.items():
        s = re.sub(
            rf"'{re.escape(old)}'!\s*",
            f"'{new}'!",
            s,
        )
        s = re.sub(
            rf"(?<![\w']){re.escape(old)}!\s*",
            f"'{new}'!",
            s,
        )
        s = s.replace(f'"{old}"', f'"{new}"')

    return s


class WorksheetProxy:
    def __init__(self, ws, renames):
        self._ws = ws
        self._renames = renames

    def _rw(self, s):
        return _rewrite_formula(s, self._renames)

    def write_formula(self, *args, **kwargs):
        args = list(args)
        # Two signatures: (row, col, formula, ...) or (cell, formula, ...)
        if len(args) >= 3 and isinstance(args[2], str):
            args[2] = self._rw(args[2])
        elif len(args) >= 2 and isinstance(args[1], str):
            args[1] = self._rw(args[1])
        return self._ws.write_formula(*args, **kwargs)

    def write_array_formula(self, *args, **kwargs):
        args = list(args)
        # (first_row, first_col, last_row, last_col, formula, ...) or
        # (range_str, formula, ...)
        for i, a in enumerate(args):
            if isinstance(a, str) and a.startswith("="):
                args[i] = self._rw(a)
        return self._ws.write_array_formula(*args, **kwargs)

    def write_dynamic_array_formula(self, *args, **kwargs):
        args = list(args)
        for i, a in enumerate(args):
            if isinstance(a, str) and a.startswith("="):
                args[i] = self._rw(a)
        return self._ws.write_dynamic_array_formula(*args, **kwargs)

    def write(self, *args, **kwargs):
        # write() dispatches by type; rewrite any string arg that looks like a formula
        args = list(args)
        for i, a in enumerate(args):
            if isinstance(a, str) and a.startswith("="):
                args[i] = self._rw(a)
        return self._ws.write(*args, **kwargs)

    def insert_chart(self, *args, **kwargs):
        # Unwrap any ChartProxy back to its underlying real xlsxwriter Chart.
        # xlsxwriter writes attributes on the chart object during/after this
        # call; if it sees the proxy, the writes land on the proxy instead of
        # the real chart and chart XML serialization fails — Excel then
        # silently drops the drawing parts at open time.
        args = [a._chart if isinstance(a, ChartProxy) else a for a in args]
        return self._ws.insert_chart(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._ws, name)


class ChartProxy:
    def __init__(self, chart, renames):
        self._chart = chart
        self._renames = renames

    def _rw(self, s):
        return _rewrite_formula(s, self._renames)

    def add_series(self, opts):
        opts = dict(opts)
        for key in ("values", "categories", "name"):
            if key in opts and isinstance(opts[key], str):
                opts[key] = self._rw(opts[key])
        return self._chart.add_series(opts)

    def set_categories(self, val):
        if isinstance(val, str):
            val = self._rw(val)
        return self._chart.set_categories(val)

    def set_values(self, val):
        if isinstance(val, str):
            val = self._rw(val)
        return self._chart.set_values(val)

    def __getattr__(self, name):
        return getattr(self._chart, name)


class WorkbookProxy:
    """
    Wraps a single real xlsxwriter.Workbook. Every add_worksheet() call is
    routed to the real workbook with a project-prefixed name. Formula writes
    on the returned worksheet are rewritten so sheet-name references inside
    formulas point at the renamed sheets.
    """

    def __init__(self, real_wb, sheet_prefix, renames):
        self._wb = real_wb
        self._prefix = sheet_prefix
        # `renames` is pre-seeded with all sheet-name remappings this project
        # will use, so formula writes can rewrite references to sheets that
        # have not been created yet.
        self._renames = renames

    def add_worksheet(self, name=None):
        if name is None:
            name = f"Sheet{len(self._wb.worksheets()) + 1}"
        new_name = self._renames.get(name, f"{self._prefix} - {name}")
        self._renames.setdefault(name, new_name)
        ws = self._wb.add_worksheet(new_name)
        return WorksheetProxy(ws, self._renames)

    def add_chart(self, opts):
        chart = self._wb.add_chart(opts)
        return ChartProxy(chart, self._renames)

    def close(self):
        # No-op; the combiner closes the real workbook once at the end.
        pass

    def __getattr__(self, name):
        return getattr(self._wb, name)


def _run_with_proxy(module, fn_name, real_wb, prefix, renames,
                    skip_interface=False):
    """Monkey-patch module.xlsxwriter.Workbook -> a factory returning the
    proxy, invoke the named create_* function, then restore the original
    module attr.

    When ``skip_interface`` is True, also stub the module's
    add_interface_sheet binding so no second APEX_ACCERT_Interface sheet is
    created and no EXT_* defined names are re-declared on the shared real
    workbook. The stub returns an empty dict, matching the real function's
    return signature so the caller's ``interface_map = add_interface_sheet(...)``
    assignment continues to work.
    """
    original = module.xlsxwriter
    proxy_wb = WorkbookProxy(real_wb, prefix, renames)

    original_add_iface = None
    if skip_interface and hasattr(module, "add_interface_sheet"):
        original_add_iface = module.add_interface_sheet
        module.add_interface_sheet = lambda wb, **kw: {}

    class _FakeXlsxwriter:
        # The source scripts only call xlsxwriter.Workbook(...) — delegate
        # everything else to the real module.
        Workbook = staticmethod(lambda _path=None, *a, **kw: proxy_wb)

        def __getattr__(self, name):
            return getattr(original, name)

    try:
        module.xlsxwriter = _FakeXlsxwriter()
        getattr(module, fn_name)()
    finally:
        module.xlsxwriter = original
        if original_add_iface is not None:
            module.add_interface_sheet = original_add_iface


def build(out_path=OUTPUT_FILENAME):
    """Build the combined greenfield + C2N + uprate workbook at out_path."""
    real_wb = xlsxwriter.Workbook(out_path)

    # Each `renames` dict maps the ORIGINAL hardcoded sheet name (as it
    # appears in the source script's add_worksheet() call AND its formula
    # strings) to the new prefixed name in the combined workbook. The
    # ACCERT interface sheet keeps its original name in every project's
    # dict so all three sheet-groups share it.
    interface = {INTERFACE_SHEET: INTERFACE_SHEET}

    gf_renames = {
        **interface,
        "PPA Calculator": "Greenfield - PPA",
        "Cash Flow DCF": "Greenfield - DCF",
    }
    c2n_renames = {
        **interface,
        "PPA Calculator": "C2N - PPA",
        "Cash Flow DCF": "C2N - DCF",
    }
    up_renames = {
        **interface,
        "PPA Calculator": "Uprate - PPA",
        # Uprate has a base "Cash Flow DCF" plus four phased DCF sheets.
        "Cash Flow DCF": "Uprate - DCF",
        "DCF_1U": "Uprate - DCF_1U",
        "DCF_2U": "Uprate - DCF_2U",
        "DCF_3U": "Uprate - DCF_3U",
        "DCF_All": "Uprate - DCF_All",
    }

    # First project creates the shared APEX_ACCERT_Interface sheet and its
    # workbook-scoped defined names. C2N and Uprate skip that step; their
    # formulas still resolve the EXT_* names via the shared sheet.
    _run_with_proxy(gf_mod, "create_ppa_tool", real_wb,
                    "Greenfield", gf_renames, skip_interface=False)
    _run_with_proxy(c2n_mod, "create_ppa_tool", real_wb,
                    "C2N", c2n_renames, skip_interface=True)
    _run_with_proxy(up_mod, "create_uprate", real_wb,
                    "Uprate", up_renames, skip_interface=True)

    real_wb.close()
    return out_path


def main():
    print(f"Wrote {build()}")


if __name__ == "__main__":
    main()

"""Greenfield scenario using the configured OCC scaling law and standard
grid-connection cost.

Scenario-specific cost components feed the shared pricing engine in
``apex.scenarios._engine``. Numeric reference values are maintained in the
integration regression tests.
"""


from __future__ import annotations

from apex.io.inputs import ScenarioInput
from apex.io.results import ScenarioResult, ModeResults
from apex.core import occ as occ_mod, om as om_mod
from apex.scenarios import _engine

_PHASED_NOTE = ("Phased modes are computed by the 100-column annual DCF engine "
                "(core/dcf.py; 60-year operating life per unit), "
                "validated to reproduce the legacy workbook's phased values exactly.")


def _evaluate(inp: ScenarioInput):
    occ_1st = occ_mod.occ_boak(inp)                      # greenfield scaling law
    gcc = occ_mod.gcc_per_kwe(inp)                       # standard $100/kWe * vintage
    est = om_mod.est_total_om(inp)
    vom = om_mod.vom_per_mwh(inp)
    fuel = om_mod.fuel_per_mwh(inp)
    return _engine.evaluate_from_components(
        inp, occ_1st=occ_1st, gcc=gcc,
        est_total_om_mwh=est, vom_mwh=vom, fuel_mwh=fuel)


def compute(inp: ScenarioInput) -> ModeResults:
    """Headless numeric evaluation of Modes 1-4 for a greenfield plant."""
    modes, _ = _evaluate(inp)
    return modes


def build(inp: ScenarioInput, out_path: str | None = None) -> ScenarioResult:
    """Evaluate the greenfield scenario; write the workbook if out_path is given."""
    modes, extras = _evaluate(inp)
    result = ScenarioResult(
        modes=modes,
        occ_1st_unit_per_kwe=extras["occ_1st_unit_per_kwe"],
        effective_avg_occ_per_kwe=extras["effective_avg_occ_per_kwe"],
        tci_all_at_once_per_kwe=extras["tci_all_at_once_per_kwe"],
        capacity_factor=extras["capacity_factor"],
        total_cap_mwe=extras["total_cap_mwe"],
        gcc_per_kwe=extras["gcc_per_kwe"],
        xlsx_path=None,
        notes=(_PHASED_NOTE,),
    )
    if out_path:
        from apex.reporting.writer import write_summary_workbook
        write_summary_workbook(inp, result, "greenfield", out_path)
        result = ScenarioResult(**{**result.__dict__, "xlsx_path": out_path})
    return result

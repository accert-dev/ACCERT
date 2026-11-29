"""APEX - Argonne Power Purchase Agreement Explorer.

Top-level public API. These five functions are the stable surface that user
scripts, the coupling agent, and ACCERT call. They delegate to the scenario
wrappers; the heavy math lives in apex.core.

    import apex
    from apex.io import ScenarioInput
    res = apex.compute_lcoe(ScenarioInput())          # headless numeric
    apex.run_greenfield(ScenarioInput(), "gf.xlsx")   # results workbook

The equation layer is documented in the APEX Technical Documentation; each core
module cites its section. For the full spreadsheet-identical workbooks, see
apex.build_combined_excel / apex.build_reliability_excel.
"""

from __future__ import annotations

from apex.version import __version__, MANUAL_REV
from apex.io.inputs import (
    ScenarioInput,
    TechnicalInputs,
    FinancialInputs,
    TaxCreditInputs,
    UprateInputs,
    ExternalOverrides,
)
from apex.io.results import ModeResults, ScenarioResult
from apex.scenarios import greenfield as _greenfield
from apex.scenarios import c2n as _c2n
from apex.scenarios import uprate as _uprate
from apex.reporting import combine as _combine
from apex.reliability import ReliabilityInputs, run_reliability

__all__ = [
    "__version__",
    "MANUAL_REV",
    "ScenarioInput",
    "TechnicalInputs",
    "FinancialInputs",
    "TaxCreditInputs",
    "UprateInputs",
    "ExternalOverrides",
    "ModeResults",
    "ScenarioResult",
    "run_greenfield",
    "run_c2n",
    "run_uprate",
    "compute_lcoe",
    "combine",
    # reliability (separate concern; emits its own workbook)
    "ReliabilityInputs",
    "run_reliability",
    # Excel mode (full legacy-identical workbooks)
    "build_combined_excel",
    "build_reliability_excel",
]


def run_greenfield(inputs: ScenarioInput, out_path: str | None = None) -> ScenarioResult:
    """Build the Greenfield results workbook. If out_path is None, evaluate
    Modes 1-4 numerically without writing Excel."""
    return _greenfield.build(inputs, out_path=out_path)


def run_c2n(inputs: ScenarioInput, out_path: str | None = None) -> ScenarioResult:
    """Coal-to-nuclear variant (INL retrofit OCC, GCC=0, 1.1x brownfield O&M)."""
    return _c2n.build(inputs, out_path=out_path)


def run_uprate(
    inputs: ScenarioInput,
    strategies: tuple[str, ...] = ("1U", "2U", "3U", "All"),
    occ_source: str | None = None,
    out_path: str | None = None,
) -> ScenarioResult:
    """Evaluate the Uprate scenario numerically."""
    return _uprate.build(
        inputs,
        strategies=strategies,
        occ_source=occ_source,
        out_path=out_path,
    )

def compute_lcoe(inputs: ScenarioInput, scenario: str = "greenfield") -> ModeResults:
    """Headless numeric evaluation of Modes 1-4 (no Excel). Primary entry point
    for ACCERT coupling and pytest regression. `scenario` selects the wrapper."""
    wrappers = {"greenfield": _greenfield, "c2n": _c2n, "uprate": _uprate}
    if scenario not in wrappers:
        raise ValueError(f"unknown scenario {scenario!r}; choose {list(wrappers)}")
    return wrappers[scenario].compute(inputs)


def combine(out_path: str) -> str:
    """Write the combined workbook (Greenfield + C2N + Uprate + shared ACCERT
    interface sheet) to out_path and return the path.

    The combined builder always emits all three built-in scenarios; there is no
    per-project selection. For a single headless scenario use compute_lcoe()."""
    return _combine.combine_workbooks(out_path)


def build_combined_excel(out_path: str) -> str:
    """Excel mode: write the full combined Greenfield + C2N + Uprate workbook
    (live formulas, DCF sheets, shared ACCERT interface sheet) to out_path."""
    from apex import excel
    return excel.build_combined_workbook(out_path)


def build_reliability_excel(out_path: str) -> str:
    """Excel mode: write the full standalone reliability workbook to out_path."""
    from apex import excel
    return excel.build_reliability_workbook(out_path)

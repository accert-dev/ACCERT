"""APEX - Argonne Power Purchase Agreement Explorer.

Top-level public API. These five functions are the stable surface that user
scripts, the coupling agent, and ACCERT call. They delegate to the scenario
wrappers; the heavy math lives in apex.core.

    import apex
    from apex.io import ScenarioInput
    res = apex.compute_lcoe(ScenarioInput())          # headless numeric
    apex.run_greenfield(ScenarioInput(), "gf.xlsx")   # results workbook

The equation layer is documented in the APEX Technical Documentation; each core
module cites its section.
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
    # reliability (separate concern; emits its own workbook)
    "ReliabilityInputs",
    "run_reliability",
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

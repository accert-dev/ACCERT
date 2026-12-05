"""apex.io - input/output dataclasses and configuration helpers.

This package re-exports the stable public input/output contract so callers
can write ``from apex.io import ScenarioInput`` instead of importing from
individual implementation modules.
"""

from apex.io.inputs import (
    ExternalOverrides,
    FinancialInputs,
    ScenarioInput,
    TaxCreditInputs,
    TechnicalInputs,
    UprateInputs,
)
from apex.io.results import ModeResults, ScenarioResult
from apex.io.config import (
    load_reliability,
    load_scenario,
    reliability_from_dict,
    save_reliability,
    save_scenario,
    scenario_from_dict,
)

__all__ = [
    "ScenarioInput",
    "TechnicalInputs",
    "FinancialInputs",
    "TaxCreditInputs",
    "UprateInputs",
    "ExternalOverrides",
    "ModeResults",
    "ScenarioResult",
    "load_scenario",
    "save_scenario",
    "scenario_from_dict",
    "load_reliability",
    "save_reliability",
    "reliability_from_dict",
]
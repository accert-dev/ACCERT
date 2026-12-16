"""Read and write APEX scenario and reliability JSON files."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from pathlib import Path

from apex.io.inputs import ScenarioInput
from apex.reliability.inputs import ReliabilityInputs


def _scenario_base(scenario: str | None) -> ScenarioInput:
    if scenario is None:
        return ScenarioInput()

    if scenario == "greenfield":
        return ScenarioInput.greenfield_defaults()

    if scenario == "c2n":
        return ScenarioInput.c2n_defaults()

    if scenario == "uprate":
        return ScenarioInput.uprate_defaults()

    raise ValueError(
        f"unknown scenario {scenario!r}; "
        "expected None, 'greenfield', 'c2n', or 'uprate'"
    )


def scenario_from_dict(
    data: dict,
    *,
    scenario: str | None = None,
) -> ScenarioInput:
    """Build ScenarioInput, optionally using scenario-specific defaults."""
    base = _scenario_base(scenario)

    technical = replace(
        base.technical,
        **data.get("technical", {}),
    )
    financial = replace(
        base.financial,
        **data.get("financial", {}),
    )
    tax = replace(
        base.tax,
        **data.get("tax", {}),
    )

    uprate = replace(
        base.uprate,
        **data.get("uprate", {}),
    )

    # Optional BESS storage section. JSON has no tuple type, so a list of
    # construction spend fractions is converted back to a tuple.
    storage_raw = dict(data.get("storage", {}))
    if isinstance(storage_raw.get("construction_spend_fractions"), list):
        storage_raw["construction_spend_fractions"] = tuple(
            storage_raw["construction_spend_fractions"]
        )
    storage = replace(base.storage, **storage_raw) if storage_raw else base.storage

    override_values = {}
    for name, value in data.get("overrides", {}).items():
        if name == "source_label":
            override_values[name] = value
        elif isinstance(value, list):
            override_values[name] = tuple(value)
        else:
            override_values[name] = value

    overrides = replace(
        base.overrides,
        **override_values,
    )

    top = {
        key: value
        for key, value in data.items()
        if key not in {
            "technical",
            "financial",
            "tax",
            "uprate",
            "overrides",
            "storage",
        }
    }

    return replace(
        base,
        technical=technical,
        financial=financial,
        tax=tax,
        overrides=overrides,
        uprate=uprate,
        storage=storage,
        **top,
    )


def load_scenario(
    path: str | Path,
    *,
    scenario: str | None = None,
) -> ScenarioInput:
    """Load ScenarioInput from JSON."""
    with open(path, "r", encoding="utf-8") as stream:
        data = json.load(stream)

    if not isinstance(data, dict):
        raise ValueError("Scenario JSON root must be an object")

    return scenario_from_dict(data, scenario=scenario)


def save_scenario(
    inp: ScenarioInput,
    path: str | Path,
) -> str:
    """Write ScenarioInput to JSON and return the path as a string."""
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(asdict(inp), stream, indent=2)

    return str(path)


def reliability_from_dict(data: dict) -> ReliabilityInputs:
    """Build ReliabilityInputs from a dictionary."""
    return ReliabilityInputs.from_dict(data)


def load_reliability(path: str | Path) -> ReliabilityInputs:
    """Load ReliabilityInputs from JSON."""
    return ReliabilityInputs.from_json(path)


def save_reliability(
    inp: ReliabilityInputs,
    path: str | Path,
) -> str:
    """Write ReliabilityInputs to JSON and return the path as a string."""
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(inp.to_dict(), stream, indent=2)

    return str(path)
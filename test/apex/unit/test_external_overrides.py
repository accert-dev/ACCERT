"""Regression tests for external ACCERT cost overrides."""

from __future__ import annotations

from dataclasses import replace

import pytest

import apex
from apex.core import om, plant
from apex.io.inputs import ExternalOverrides, ScenarioInput
from apex.scenarios import c2n


def _scenario_defaults(scenario: str) -> ScenarioInput:
    """Return canonical inputs for a supported numeric scenario."""
    if scenario == "greenfield":
        return ScenarioInput.greenfield_defaults()

    if scenario == "c2n":
        return ScenarioInput.c2n_defaults()

    raise ValueError(f"unsupported test scenario: {scenario!r}")


@pytest.mark.parametrize("scenario", ["greenfield", "c2n"])
def test_enabled_fom_override_changes_mode1(scenario: str) -> None:
    """Changing the external FOM value changes the computed price."""
    base = _scenario_defaults(scenario)

    low_input = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 10.0),
        ),
    )
    high_input = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 500.0),
        ),
    )

    low_result = apex.compute_lcoe(
        low_input,
        scenario=scenario,
    )
    high_result = apex.compute_lcoe(
        high_input,
        scenario=scenario,
    )

    assert high_result.mode1_lcoe_std > low_result.mode1_lcoe_std


@pytest.mark.parametrize("scenario", ["greenfield", "c2n"])
def test_zero_fom_override_is_honored(scenario: str) -> None:
    """An enabled zero override means zero FOM, not use the default."""
    base = _scenario_defaults(scenario)

    zero_fom = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 0.0),
        ),
    )

    zero_result = apex.compute_lcoe(
        zero_fom,
        scenario=scenario,
    )
    default_result = apex.compute_lcoe(
        base,
        scenario=scenario,
    )

    assert zero_result.mode1_lcoe_std < default_result.mode1_lcoe_std


def test_scenario_component_resolver_preserves_internal_components() -> None:
    """The resolver uses components supplied by the scenario wrapper."""
    inp = ScenarioInput()

    result = om.resolve_fixed_om_per_kwe_yr(
        inp,
        0.90,
        est_total_om_mwh=40.0,
        vom_mwh=5.0,
    )

    assert result == pytest.approx(
        (40.0 - 5.0) * 8.760 * 0.90
    )


def test_scenario_component_resolver_prefers_external_fom() -> None:
    """An external FOM replaces scenario-specific internal components."""
    inp = ScenarioInput(
        overrides=ExternalOverrides(
            fom=(True, 123.0),
        ),
    )

    result = om.resolve_fixed_om_per_kwe_yr(
        inp,
        0.90,
        est_total_om_mwh=40.0,
        vom_mwh=5.0,
    )

    assert result == pytest.approx(123.0)


def test_greenfield_fom_reverse_calculation() -> None:
    """External FOM reverse-calculates total O&M using VOM, not fuel."""
    base = ScenarioInput.greenfield_defaults()
    inp = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 150.0),
            vom=(True, 4.0),
            fuel=(True, 12.0),
        ),
    )

    cf = plant.capacity_factor(inp.technical)

    assert om.vom_per_mwh(inp) == pytest.approx(4.0)
    assert om.fuel_per_mwh(inp) == pytest.approx(12.0)
    assert om.fixed_om_per_kwe_yr(inp, cf) == pytest.approx(150.0)
    assert om.est_total_om(inp) == pytest.approx(
        150.0 / (8.760 * cf) + 4.0
    )


def test_c2n_fom_reverse_calculation() -> None:
    """C2N external FOM reverse calculation preserves C2N defaults."""
    base = ScenarioInput.c2n_defaults()
    inp = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 180.0),
            vom=(True, 4.5),
            fuel=(True, 14.0),
        ),
    )

    cf = plant.capacity_factor(inp.technical)
    est_total_om, vom, fuel = c2n._om_components(inp)

    assert vom == pytest.approx(4.5)
    assert fuel == pytest.approx(14.0)
    assert est_total_om == pytest.approx(
        180.0 / (8.760 * cf) + 4.5
    )


def test_explicit_zero_fom_reverse_calculation() -> None:
    """A zero external FOM makes displayed total O&M equal VOM."""
    base = ScenarioInput.greenfield_defaults()
    inp = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 0.0),
            vom=(True, 4.0),
        ),
    )

    cf = plant.capacity_factor(inp.technical)

    assert om.fixed_om_per_kwe_yr(inp, cf) == pytest.approx(0.0)
    assert om.est_total_om(inp) == pytest.approx(4.0)
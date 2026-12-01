"""Integration tests for the numeric Uprate scenario engine.

These tests cover scenario defaults, strategy sizing, OCC-source selection,
external cost overrides, JSON round trips, CLI execution, and basic pricing
invariants. Exact price regressions should be added only after independent
comparison with a recalculated formula-driven Uprate workbook.
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

import apex
from apex.core import plant
from apex.io.config import load_scenario, save_scenario
from apex.io.inputs import (
    ExternalOverrides,
    ScenarioInput,
    UprateInputs,
)
from apex.io.results import ModeResults
from apex.scenarios import uprate as uprate_mod


def test_uprate_canonical_defaults():
    """Canonical numeric defaults match the formula-driven Uprate case."""
    inp = ScenarioInput.uprate_defaults()

    assert inp.technical.unit_capacity_mwe == pytest.approx(1000.0)
    assert inp.technical.n_units == 3
    assert inp.technical.unplanned_outage_frac == pytest.approx(0.02)
    assert inp.dc_peak_load_mwe == pytest.approx(100.0)
    assert inp.dollar_year == "USD2025"
    assert inp.construction_duration_years == 5
    assert inp.phasing_strategy == "One by one"
    assert inp.apply_multi_unit_saving is False
    assert inp.residual_value_pct == pytest.approx(0.0)

    assert inp.uprate.reactor_type == "PWR"
    assert inp.uprate.occ_source == "Default"
    assert inp.uprate.report_strategy == "1U"
    assert inp.uprate.fom_multiplier == pytest.approx(1.0)
    assert inp.uprate.fuel_multiplier == pytest.approx(1.0)
    assert inp.uprate.learning_rate == pytest.approx(0.0)


def test_uprate_default_numeric_run():
    """The canonical 1U case evaluates all four pricing modes."""
    inp = ScenarioInput.uprate_defaults()
    result = apex.run_uprate(inp)

    # 100 MWe on one 1000 MWe PWR is a 10% EPU.
    assert result.occ_1st_unit_per_kwe == pytest.approx(5200.0)
    assert result.total_cap_mwe == pytest.approx(100.0)
    assert result.gcc_per_kwe == pytest.approx(110.0)
    assert result.capacity_factor == pytest.approx(
        plant.capacity_factor(inp.technical)
    )

    values = (
        result.modes.mode1_lcoe_std,
        result.modes.mode1_lcoe_phased,
        result.modes.mode2_ppa_std,
        result.modes.mode2_ppa_phased,
        result.modes.mode3_ppa_std,
        result.modes.mode3_ppa_phased,
        result.modes.mode4_ppa_std,
        result.modes.mode4_ppa_phased,
    )

    assert all(math.isfinite(value) for value in values)
    assert all(value > 0.0 for value in values)


def test_uprate_compute_lcoe_public_api():
    """The stable compute_lcoe entry point supports Uprate."""
    inp = ScenarioInput.uprate_defaults()
    modes = apex.compute_lcoe(inp, scenario="uprate")

    assert isinstance(modes, ModeResults)
    assert modes.mode1_lcoe_std > 0.0
    assert modes.mode1_lcoe_phased > 0.0


def test_uprate_four_strategies_classification_and_sizing():
    """A 3x1000 MWe PWR site distributes a 100 MWe Uprate correctly."""
    inp = ScenarioInput.uprate_defaults()
    results = uprate_mod.evaluate_all_strategies(inp)

    one = results["1U"]
    assert one.applicable is True
    assert one.n_units_uprated == 1
    assert one.uprate_pct == pytest.approx(0.10)
    assert one.uprate_type == "EPU"
    assert one.per_unit_uprate_mwe == pytest.approx(100.0)
    assert one.total_uprate_mwe == pytest.approx(100.0)

    two = results["2U"]
    assert two.applicable is True
    assert two.n_units_uprated == 2
    assert two.uprate_pct == pytest.approx(0.05)
    assert two.uprate_type == "SPU"
    assert two.per_unit_uprate_mwe == pytest.approx(50.0)
    assert two.total_uprate_mwe == pytest.approx(100.0)

    three = results["3U"]
    assert three.applicable is True
    assert three.n_units_uprated == 3
    assert three.uprate_pct == pytest.approx(1.0 / 30.0)
    assert three.uprate_type == "SPU"
    assert three.per_unit_uprate_mwe == pytest.approx(100.0 / 3.0)
    assert three.total_uprate_mwe == pytest.approx(100.0)

    all_units = results["All"]
    assert all_units.applicable is True
    assert all_units.n_units_uprated == 3
    assert all_units.uprate_pct == pytest.approx(1.0 / 30.0)
    assert all_units.uprate_type == "SPU"
    assert all_units.total_uprate_mwe == pytest.approx(100.0)


def test_uprate_strategy_aliases_are_accepted():
    """Workbook-style strategy names normalize to numeric API names."""
    inp = ScenarioInput.uprate_defaults()

    assert uprate_mod.evaluate_strategy(inp, "1 Unit").strategy == "1U"
    assert uprate_mod.evaluate_strategy(inp, "2 Units").strategy == "2U"
    assert uprate_mod.evaluate_strategy(inp, "3 Units").strategy == "3U"
    assert uprate_mod.evaluate_strategy(inp, "All Units").strategy == "All"


def test_uprate_unavailable_strategy_returns_zero_result():
    """A 3U strategy is unavailable at a two-unit site."""
    base = ScenarioInput.uprate_defaults()
    inp = replace(
        base,
        technical=replace(base.technical, n_units=2),
    )

    result = uprate_mod.evaluate_strategy(inp, "3U")

    assert result.applicable is False
    assert result.n_units_uprated == 0
    assert result.uprate_type == "N/A"
    assert result.modes == ModeResults()


def test_uprate_exceeds_pwr_limit_raises():
    """A 30% single-unit PWR Uprate exceeds the 25% maximum."""
    base = ScenarioInput.uprate_defaults()
    inp = replace(
        base,
        technical=replace(base.technical, n_units=1),
        dc_peak_load_mwe=300.0,
    )

    with pytest.raises(
        ValueError,
        match="exceeds the maximum Uprate limit",
    ):
        apex.compute_lcoe(inp, scenario="uprate")


def test_uprate_requires_usd2025():
    """The current Uprate implementation is explicitly USD2025-only."""
    base = ScenarioInput.uprate_defaults()
    inp = replace(base, dollar_year="USD2022")

    with pytest.raises(
        ValueError,
        match="defined in USD2025 only",
    ):
        apex.compute_lcoe(inp, scenario="uprate")


def test_uprate_occ_source_from_inputs_is_respected():
    """run_uprate must not overwrite the OCC source stored in UprateInputs."""
    base = ScenarioInput.uprate_defaults()

    default_result = apex.run_uprate(base)

    inl_input = replace(
        base,
        uprate=replace(base.uprate, occ_source="INL 2025"),
    )
    inl_result = apex.run_uprate(inl_input)

    # Canonical 10% PWR case is EPU.
    assert default_result.occ_1st_unit_per_kwe == pytest.approx(5200.0)
    assert inl_result.occ_1st_unit_per_kwe == pytest.approx(7938.0)
    assert (
        inl_result.modes.mode1_lcoe_std
        > default_result.modes.mode1_lcoe_std
    )


def test_uprate_explicit_occ_source_argument_overrides_inputs():
    """An explicit API argument may override UprateInputs.occ_source."""
    inp = ScenarioInput.uprate_defaults()

    modes_default = uprate_mod.compute(inp, occ_source="Default")
    modes_inl = uprate_mod.compute(inp, occ_source="INL 2025")

    assert modes_inl.mode1_lcoe_std > modes_default.mode1_lcoe_std


def test_uprate_mur_inl_cost_is_lower_than_default():
    """INL 2025 MUR OCC is lower than the APEX screening default."""
    base = ScenarioInput.uprate_defaults()
    inp = replace(base, dc_peak_load_mwe=20.0)

    default_result = uprate_mod.evaluate_strategy(
        inp,
        "1U",
        occ_source="Default",
    )
    inl_result = uprate_mod.evaluate_strategy(
        inp,
        "1U",
        occ_source="INL 2025",
    )

    assert default_result.uprate_type == "MUR"
    assert inl_result.uprate_type == "MUR"
    assert default_result.occ_1st_unit_per_kwe == pytest.approx(5200.0)
    assert inl_result.occ_1st_unit_per_kwe == pytest.approx(1412.0)
    assert (
        inl_result.modes.mode1_lcoe_std
        < default_result.modes.mode1_lcoe_std
    )


def test_uprate_fom_and_fuel_multipliers_raise_price():
    """Higher internal FOM and fuel assumptions increase Mode 1 price."""
    base = ScenarioInput.uprate_defaults()
    higher = replace(
        base,
        uprate=replace(
            base.uprate,
            fom_change="+10%",
            fuel_change="+10%",
        ),
    )

    base_modes = apex.compute_lcoe(base, scenario="uprate")
    higher_modes = apex.compute_lcoe(higher, scenario="uprate")

    assert higher_modes.mode1_lcoe_std > base_modes.mode1_lcoe_std


def test_uprate_external_fom_replaces_internal_fom():
    """External FOM is used directly and reverses total O&M using VOM."""
    base = ScenarioInput.uprate_defaults()
    inp = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 120.0),
            vom=(True, 3.5),
            fuel=(True, 15.0),
        ),
    )

    strategy = uprate_mod.evaluate_strategy(inp, "1U")
    cf = plant.capacity_factor(inp.technical)

    assert strategy.fom_per_kwe_yr == pytest.approx(120.0)
    assert strategy.vom_per_mwh == pytest.approx(3.5)
    assert strategy.fuel_per_mwh == pytest.approx(15.0)
    assert strategy.est_site_om_per_mwh == pytest.approx(
        120.0 / (8.760 * cf) + 3.5
    )


def test_uprate_zero_external_fom_is_honored():
    """An enabled zero FOM means zero, not fallback to the internal value."""
    base = ScenarioInput.uprate_defaults()
    inp = replace(
        base,
        overrides=ExternalOverrides(
            fom=(True, 0.0),
            vom=(True, 3.5),
        ),
    )

    strategy = uprate_mod.evaluate_strategy(inp, "1U")

    assert strategy.fom_per_kwe_yr == pytest.approx(0.0)
    assert strategy.est_site_om_per_mwh == pytest.approx(3.5)


def test_uprate_external_occ_remains_first_unit_base():
    """External OCC is not escalated and remains subject to configured factors."""
    base = ScenarioInput.uprate_defaults()
    inp = replace(
        base,
        uprate=replace(base.uprate, report_strategy="All"),
        apply_multi_unit_saving=True,
        overrides=ExternalOverrides(occ=(True, 6000.0)),
    )

    strategy = uprate_mod.evaluate_strategy(inp, "All")

    assert strategy.occ_1st_unit_per_kwe == pytest.approx(6000.0)
    assert strategy.effective_avg_occ_per_kwe < 6000.0
    assert strategy.effective_avg_occ_per_kwe > 0.0


def test_uprate_build_rejects_missing_selected_strategy():
    """The strategies argument is meaningful and must include the selection."""
    inp = ScenarioInput.uprate_defaults()

    with pytest.raises(
        ValueError,
        match="is not in requested strategies",
    ):
        apex.run_uprate(
            inp,
            strategies=("2U", "3U", "All"),
        )


def test_uprate_json_round_trip_preserves_configuration(tmp_path):
    """Uprate settings and external-source provenance survive JSON I/O."""
    base = ScenarioInput.uprate_defaults()
    custom = replace(
        base,
        uprate=UprateInputs(
            reactor_type="BWR",
            occ_source="INL 2025",
            report_strategy="2 Units",
            fom_change="+5%",
            fuel_change="+3%",
            learning_rate=0.01,
        ),
        overrides=ExternalOverrides(
            occ=(True, 6000.0),
            source_label="ACCERT test run",
        ),
    )

    path = tmp_path / "uprate.json"
    save_scenario(custom, path)
    loaded = load_scenario(path, scenario="uprate")

    assert loaded == custom
    assert loaded.uprate.report_strategy == "2U"
    assert loaded.overrides.source_label == "ACCERT test run"


def test_uprate_cli_headless(capsys):
    """The top-level CLI runs the numeric Uprate scenario."""
    from apex.cli import main

    assert main(["uprate"]) == 0

    output = capsys.readouterr().out
    assert "ModeResults" in output


def test_uprate_cli_writes_summary_workbook(tmp_path):
    """The numeric CLI can write an Uprate summary workbook."""
    from apex.cli import main

    output = tmp_path / "uprate-summary.xlsx"

    assert main(
        [
            "uprate",
            "--out",
            str(output),
        ]
    ) == 0

    assert output.exists()

"""Regression and property tests for the optional BESS storage price adder.

Storage is OFF by default (StorageInputs.enabled=False in the numeric engine,
BESS_ENABLED="No" in the formula workbooks), so the canonical reference results
are unchanged. When enabled, a per-mode $/MWh adder is added to both the
standard and phased price of every mode.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

import apex
from apex.core import storage
from apex.io.inputs import ScenarioInput, StorageInputs

_MODES = (
    ("mode1", "mode1_lcoe"),
    ("mode2", "mode2_ppa"),
    ("mode3", "mode3_ppa"),
    ("mode4", "mode4_ppa"),
)

# Storage adder ($/MWh) at each scenario's canonical defaults with the default
# battery (0.20 x installed capacity -- the incremental uprated capacity for
# Uprate --, 4 h, USD2022 costs escalated to USD2025). The formula-driven
# workbooks give the same adder with BESS_ENABLED="Yes" (e.g. Greenfield and
# Uprate Mode 3 4.7442, C2N Mode 3 4.6967). Greenfield and Uprate coincide
# because the adder depends only on CF, the data-center/capacity ratio and the
# financing, which are the same in the two canonical cases.
_EXPECTED_ADDERS = {
    "greenfield": {"mode1": 4.784523, "mode2": 4.784523,
                   "mode3": 4.744184, "mode4": 4.619567},
    "c2n": {"mode1": 4.683516, "mode2": 4.636681,
            "mode3": 4.696742, "mode4": 4.522043},
    "uprate": {"mode1": 4.784523, "mode2": 4.784523,
               "mode3": 4.744184, "mode4": 4.619567},
}


def _defaults(scenario: str) -> ScenarioInput:
    return getattr(ScenarioInput, f"{scenario}_defaults")()


def _adders(scenario: str, base: ScenarioInput, st: StorageInputs) -> dict:
    """Per-mode (std, phased) price difference with storage on vs off."""
    off = apex.compute_lcoe(base, scenario)
    on = apex.compute_lcoe(replace(base, storage=st), scenario)
    return {
        key: (getattr(on, f"{attr}_std") - getattr(off, f"{attr}_std"),
              getattr(on, f"{attr}_phased") - getattr(off, f"{attr}_phased"))
        for key, attr in _MODES
    }


def test_storage_is_off_by_default():
    assert StorageInputs().enabled is False
    for scenario in ("greenfield", "c2n", "uprate"):
        assert _defaults(scenario).storage.enabled is False


def test_disabled_storage_adds_nothing():
    result = storage.storage_adders(
        StorageInputs(enabled=False),
        total_cap_mwe=6000.0, cf=0.93, gen_mwh=4.9e7, contracted_mwh=4.9e7,
        dc_consumption_mwh=4.0e7, wacc_real=0.03, wacc_nom_op=0.055,
        wacc_nom_con=0.07, inflation=0.025, tax_rate=0.257,
        project_life_yr=60, ppa_duration_yr=30, dc_ownership_share=0.4,
        dc_coc_real=0.0, dollar_year="USD2025",
    )
    assert all(result[m] == 0.0 for m in ("mode1", "mode2", "mode3", "mode4"))


@pytest.mark.parametrize("scenario", ["greenfield", "c2n", "uprate"])
def test_storage_adder_reference_values(scenario):
    adders = _adders(scenario, _defaults(scenario), StorageInputs(enabled=True))
    for mode, expected in _EXPECTED_ADDERS[scenario].items():
        std, phased = adders[mode]
        assert std == pytest.approx(expected, abs=1e-5), mode
        # Storage is built all at once, so std and phased get the same adder.
        assert phased == pytest.approx(std, abs=1e-9), mode


def test_enabling_storage_with_defaults_is_not_a_no_op():
    """Regression: StorageInputs(enabled=True) must size a non-zero battery."""
    assert StorageInputs().bess_power_frac_of_peak > 0
    adders = _adders("greenfield", _defaults("greenfield"),
                     StorageInputs(enabled=True))
    assert all(std > 0 for std, _ in adders.values())


def test_uprate_battery_is_sized_on_uprated_capacity():
    """Uprate sizes the battery on the incremental uprated capacity, not the
    whole plant: doubling the uprate target doubles the battery and its cost,
    so the per-MWh adder (cost over uprate generation) is unchanged."""
    base = _defaults("uprate")
    st = StorageInputs(enabled=True)
    small = _adders("uprate", base, st)
    large = _adders("uprate", replace(base, dc_peak_load_mwe=2 * base.dc_peak_load_mwe), st)
    for mode in ("mode1", "mode2", "mode4"):
        assert large[mode][0] == pytest.approx(small[mode][0], rel=1e-9), mode


def test_adder_scales_linearly_with_battery_size():
    base = _defaults("greenfield")
    small = _adders("greenfield", base,
                    StorageInputs(enabled=True, bess_power_frac_of_peak=0.10))
    large = _adders("greenfield", base,
                    StorageInputs(enabled=True, bess_power_frac_of_peak=0.20))
    for mode in small:
        assert large[mode][0] == pytest.approx(2 * small[mode][0], rel=1e-9)


def test_usd2025_vintage_escalates_costs_by_ten_percent():
    st = StorageInputs(enabled=True)
    usd2022 = storage.storage_costs(st, 100.0, 1.0, 0.07, 0.257)
    usd2025 = storage.storage_costs(st, 100.0, 1.10, 0.07, 0.257)
    assert usd2025["capex"] == pytest.approx(1.10 * usd2022["capex"], rel=1e-12)
    assert usd2025["annual_fom"] == pytest.approx(1.10 * usd2022["annual_fom"],
                                                  rel=1e-12)


def test_replacement_schedule_matches_workbook_closed_form():
    """The numeric replacement-vintage sum equals the workbook's closed form
    (capex x CRF(life) x ProFinFactor + FOM) / energy when the horizon is a
    whole number of battery lives."""
    st = StorageInputs(enabled=True)
    real, nominal, tax = 0.0296, 0.08, 0.257
    capex, fom, mwh = 5.0e8, 1.0e7, 4.0e6
    numeric = storage._vintage_adder(st, 60, real, nominal, mwh, capex, fom, tax)
    crf = real / (1 - (1 + real) ** -st.battery_life_years)
    profin = storage._profin_factor(tax, storage._pvd_5yr(nominal),
                                    st.bess_itc_rate)
    assert numeric == pytest.approx((capex * crf * profin + fom) / mwh, rel=1e-12)


@pytest.mark.parametrize("horizon", [10, 20, 25, 35])
def test_partial_last_battery_life_matches_workbook_closed_form(horizon):
    """When the horizon is not a whole number of battery lives, the unused years
    of the last battery are credited at their capital-recovery value, which
    reproduces the workbook's closed form for any horizon."""
    st = StorageInputs(enabled=True)  # 15-year battery life
    real, nominal, tax = 0.0296, 0.08, 0.257
    capex, fom, mwh = 5.0e8, 1.0e7, 4.0e6
    numeric = storage._vintage_adder(st, horizon, real, nominal, mwh, capex, fom, tax)
    crf = real / (1 - (1 + real) ** -st.battery_life_years)
    profin = storage._profin_factor(tax, storage._pvd_5yr(nominal),
                                    st.bess_itc_rate)
    assert numeric == pytest.approx((capex * crf * profin + fom) / mwh, rel=1e-12)


@pytest.mark.parametrize("scenario", ["greenfield", "c2n", "uprate"])
def test_twenty_year_ppa_with_storage(scenario):
    """Regression: a 20-year PPA (not a multiple of the 15-year battery life)
    used to raise; it now prices, with the same adder on std and phased."""
    base = _defaults(scenario)
    base20 = replace(base, technical=replace(base.technical, ppa_duration_yr=20))
    adders = _adders(scenario, base20, StorageInputs(enabled=True))
    for mode, (std, phased) in adders.items():
        assert std > 0, mode
        assert phased == pytest.approx(std, abs=1e-9), mode


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("enabled", "false", "enabled"),
        ("enabled", 1, "enabled"),
        ("bess_duration_hr", float("nan"), "bess_duration_hr"),
        ("energy_cost_per_kwh", float("inf"), "energy_cost_per_kwh"),
        ("bess_itc_rate", float("nan"), "bess_itc_rate"),
        ("bess_itc_rate", 1.5, "bess_itc_rate"),
        ("bess_itc_rate", -0.1, "bess_itc_rate"),
        ("bess_duration_hr", -4.0, "bess_duration_hr"),
        ("bess_duration_hr", 0.0, "bess_duration_hr"),
        ("energy_cost_per_kwh", -1.0, "energy_cost_per_kwh"),
        ("power_cost_per_kw", -1.0, "power_cost_per_kw"),
        ("grid_connection_cost_per_kwe", -1.0, "grid_connection_cost_per_kwe"),
        ("fom_fraction_of_overnight_capex", -0.01, "fom_fraction_of_overnight_capex"),
        ("bess_power_frac_of_peak", -0.2, "bess_power_frac_of_peak"),
        ("battery_life_years", 0, "battery_life_years"),
        ("battery_life_years", 2.5, "battery_life_years"),
        ("construction_years", 0, "construction_years"),
    ],
)
def test_storage_inputs_reject_invalid_values(field, value, message):
    with pytest.raises(ValueError, match=message):
        StorageInputs(**{field: value})


def test_construction_spend_fractions_are_validated():
    with pytest.raises(ValueError, match="sum to 1"):
        StorageInputs(construction_years=2, construction_spend_fractions=(0.5, 0.4))
    with pytest.raises(ValueError, match="one fraction per"):
        StorageInputs(construction_years=2, construction_spend_fractions=(1.0,))
    with pytest.raises(ValueError, match="non-negative"):
        StorageInputs(construction_years=2, construction_spend_fractions=(1.2, -0.2))
    # A valid two-year schedule is accepted.
    StorageInputs(construction_years=2, construction_spend_fractions=(0.6, 0.4))


def test_cli_bess_flags_apply_on_top_of_json_input(tmp_path):
    """`apex <scenario> --input s.json --bess ...` enables storage and keeps the
    storage settings from the JSON file that the flags do not override."""
    import argparse
    import json

    from apex.cli import _build_inputs

    path = tmp_path / "s.json"
    path.write_text(json.dumps({"storage": {"bess_duration_hr": 2.0,
                                            "bess_itc_rate": 0.4}}))
    args = argparse.Namespace(
        input=str(path), mwe=None, units=None, bess=True,
        bess_power_frac=None, bess_duration=None, bess_energy_cost=500.0,
        bess_power_cost=None, bess_grid_conn=None, bess_fom_frac=None,
        bess_life=None, bess_itc=None,
    )
    st = _build_inputs(args, "greenfield").storage
    assert st.enabled is True
    assert st.bess_duration_hr == 2.0        # from the JSON
    assert st.bess_itc_rate == 0.4           # from the JSON
    assert st.energy_cost_per_kwh == 500.0   # from the flag

    # Without any --bess flag the JSON storage section is used unchanged.
    args.bess, args.bess_energy_cost = False, None
    st = _build_inputs(args, "greenfield").storage
    assert st.enabled is False and st.bess_duration_hr == 2.0

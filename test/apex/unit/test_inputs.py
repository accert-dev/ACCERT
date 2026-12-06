"""Tests for input validation, scenario defaults, and residual-value behavior."""

from __future__ import annotations

import pytest

from apex.core import occ
from apex.io.config import scenario_from_dict
from apex.io.inputs import (
    ExternalOverrides,
    FinancialInputs,
    ScenarioInput,
    TaxCreditInputs,
    TechnicalInputs,
)


def test_residual_value_auto_50pct_at_30yr_ppa():
    inp = ScenarioInput(
        technical=TechnicalInputs(ppa_duration_yr=30)
    )
    assert inp.resolved_residual_value_pct() == 0.50


def test_residual_value_auto_66pct_at_20yr_ppa():
    inp = ScenarioInput(
        technical=TechnicalInputs(ppa_duration_yr=20)
    )
    assert inp.resolved_residual_value_pct() == 0.66


def test_explicit_residual_value_overrides_auto_rule():
    inp = ScenarioInput(
        technical=TechnicalInputs(ppa_duration_yr=30),
        residual_value_pct=0.0,
    )
    assert inp.resolved_residual_value_pct() == 0.0


def test_financial_shares_must_sum_to_one():
    with pytest.raises(ValueError, match="must sum to 1.0"):
        FinancialInputs(
            debt_share=0.8,
            equity_share=0.8,
        )


def test_financial_values_must_be_nonnegative():
    with pytest.raises(ValueError, match="non-negative"):
        FinancialInputs(
            debt_share=-0.1,
            equity_share=1.1,
        )


@pytest.mark.parametrize("bad_cd", [-1, 11, True, 5.5])
def test_scenario_input_rejects_invalid_construction_duration(bad_cd):
    with pytest.raises(ValueError, match="0 to 10"):
        ScenarioInput(
            construction_duration_years=bad_cd
        )  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_cd", [-1, 11, True, 5.5])
def test_cff_functions_reject_invalid_construction_duration(bad_cd):
    with pytest.raises(ValueError, match="0 to 10"):
        occ.cff(
            bad_cd,
            0.07,
            0.257,
        )  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="0 to 10"):
        occ.cff_weights(
            bad_cd
        )  # type: ignore[arg-type]


def test_greenfield_canonical_defaults():
    inp = ScenarioInput.greenfield_defaults()

    assert inp.technical.unit_capacity_mwe == 1000.0
    assert inp.technical.n_units == 6
    assert inp.technical.unplanned_outage_frac == 0.02
    assert inp.dc_peak_load_mwe == 6000.0
    assert inp.construction_duration_years == 7
    assert inp.phasing_strategy == "One by one"
    assert inp.tax.credit_type == "ITC"
    assert inp.tax.itc_pct == 0.30


def test_c2n_canonical_defaults():
    inp = ScenarioInput.c2n_defaults()

    assert inp.technical.unit_capacity_mwe == 330.0
    assert inp.technical.n_units == 3
    assert inp.technical.unplanned_outage_frac == 0.0
    assert inp.dc_peak_load_mwe == 1000.0
    assert inp.gcc_dollar_per_kwe == 0.0
    assert inp.construction_duration_years == 5
    assert inp.phasing_strategy == "One by one"
    assert inp.tax.credit_type == "ITC"
    assert inp.tax.itc_pct == 0.40


def test_scenario_from_dict_merges_c2n_defaults():
    inp = scenario_from_dict(
        {"technical": {"n_units": 4}},
        scenario="c2n",
    )

    assert inp.technical.unit_capacity_mwe == 330.0
    assert inp.technical.n_units == 4
    assert inp.technical.unplanned_outage_frac == 0.0
    assert inp.gcc_dollar_per_kwe == 0.0
    assert inp.construction_duration_years == 5


def test_scenario_from_dict_rejects_unknown_scenario():
    with pytest.raises(ValueError, match="unknown scenario"):
        scenario_from_dict(
            {},
            scenario="typo",
        )
def test_even_cff_weights():
    assert occ.even_cff_weights(0) == ()
    assert occ.even_cff_weights(5) == pytest.approx((0.2,) * 5)
    assert sum(occ.even_cff_weights(7)) == pytest.approx(1.0)


@pytest.mark.parametrize("bad_cd", [-1, 11, True, 5.5])
def test_even_cff_rejects_invalid_duration(bad_cd):
    with pytest.raises(ValueError, match="0 to 10"):
        occ.even_cff_weights(bad_cd)

    with pytest.raises(ValueError, match="0 to 10"):
        occ.even_cff(bad_cd, 0.07, 0.257)


@pytest.mark.parametrize(
    "kwargs, field",
    [
        ({"itc_pct": 1.2}, "itc_pct"),
        ({"itc_pct": -0.1}, "itc_pct"),
        ({"ptc_dollar_per_mwh": -1.0}, "ptc_dollar_per_mwh"),
        ({"credit_type": "itc"}, "credit_type"),
        ({"ptc_section": "45X"}, "ptc_section"),
        ({"macrs_schedule": "7-year"}, "macrs_schedule"),
    ],
)
def test_tax_credit_inputs_are_validated(kwargs, field):
    with pytest.raises(ValueError, match=field):
        TaxCreditInputs(**kwargs)


def test_tax_credit_bounds_are_inclusive():
    assert TaxCreditInputs(itc_pct=0.0).itc_pct == 0.0
    assert TaxCreditInputs(itc_pct=1.0).itc_pct == 1.0


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"occ": (True, -100.0)}, "occ value"),
        ({"fom": (True, float("nan"))}, "fom value"),
        ({"vom": (True,)}, "vom must be an"),
        ({"fuel": ("yes", 5.0)}, "fuel must be an"),
        ({"gcc": [True, 50.0]}, "gcc must be an"),
        ({"source_label": 3}, "source_label"),
    ],
)
def test_external_overrides_are_validated(kwargs, message):
    with pytest.raises(ValueError, match=message):
        ExternalOverrides(**kwargs)


def test_external_override_zero_fom_is_allowed():
    assert ExternalOverrides(fom=(True, 0.0)).fom == (True, 0.0)


def test_json_lists_become_valid_override_pairs():
    inp = scenario_from_dict({"overrides": {"occ": [True, 6200.0]}})
    assert inp.overrides.occ == (True, 6200.0)


@pytest.mark.parametrize(
    "field, value",
    [
        ("phasing_strategy", "Two phase"),
        ("occ_assumption", "Optimistic"),
        ("om_projection", "moderate"),
    ],
)
def test_scenario_choice_fields_are_validated(field, value):
    with pytest.raises(ValueError, match=field):
        ScenarioInput(**{field: value})


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_technical_inputs_reject_non_finite_values(bad_value):
    with pytest.raises(ValueError, match="unit_capacity_mwe"):
        TechnicalInputs(unit_capacity_mwe=bad_value)


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_financial_inputs_reject_non_finite_values(bad_value):
    with pytest.raises(ValueError, match="r_debt"):
        FinancialInputs(r_debt=bad_value)


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_tax_inputs_reject_non_finite_values(bad_value):
    with pytest.raises(ValueError, match="ptc_dollar_per_mwh"):
        TaxCreditInputs(ptc_dollar_per_mwh=bad_value)


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_scenario_inputs_reject_non_finite_values(bad_value):
    with pytest.raises(ValueError, match="grid_price_per_mwh"):
        ScenarioInput(grid_price_per_mwh=bad_value)


def test_json_input_rejects_non_finite_financial_value():
    with pytest.raises(ValueError, match="r_debt"):
        scenario_from_dict({"financial": {"r_debt": float("nan")}})

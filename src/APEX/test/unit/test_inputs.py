"""Tests for input validation, scenario defaults, and residual-value behavior."""

from __future__ import annotations

import pytest

from apex.core import occ
from apex.io.config import scenario_from_dict
from apex.io.inputs import (
    FinancialInputs,
    ScenarioInput,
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
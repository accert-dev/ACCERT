"""Tests for the manual MACRS override and the contracted-power-per-unit input."""

from __future__ import annotations

from apex.io.inputs import ScenarioInput, TechnicalInputs, TaxCreditInputs
from apex.core import tax_credits
from apex.core.constants import MACRS_15YR, MACRS_5YR


def test_macrs_auto_itc_uses_5yr():
    tax = TaxCreditInputs(credit_type="ITC", itc_pct=0.30, ptc_section="45U")
    assert tax_credits.resolved_schedule(tax) == MACRS_5YR          # ITC -> 48E -> 5-yr


def test_macrs_manual_override_15yr():
    tax = TaxCreditInputs(credit_type="ITC", itc_pct=0.30, macrs_schedule="15-year")
    assert tax_credits.resolved_schedule(tax) == MACRS_15YR         # forced 15-yr


def test_macrs_manual_override_5yr_for_ptc_45u():
    # 45U PTC would auto-pick 15-yr; manual override forces 5-yr.
    tax = TaxCreditInputs(credit_type="PTC", ptc_section="45U", macrs_schedule="5-year")
    assert tax_credits.resolved_schedule(tax) == MACRS_5YR


def test_dc_peak_auto_equals_total_capacity():
    inp = ScenarioInput(technical=TechnicalInputs(unit_capacity_mwe=1000.0, n_units=6))
    assert inp.resolved_dc_peak_load_mwe() == 6000.0          # auto = unit * units
    one = ScenarioInput(technical=TechnicalInputs(unit_capacity_mwe=1000.0, n_units=1))
    assert one.resolved_dc_peak_load_mwe() == 1000.0


def test_dc_peak_explicit_override():
    inp = ScenarioInput(technical=TechnicalInputs(unit_capacity_mwe=1000.0, n_units=6),
                        dc_peak_load_mwe=4000.0)
    assert inp.resolved_dc_peak_load_mwe() == 4000.0         # smaller than total is allowed


def test_contracted_power_auto_equals_dc_peak():
    inp = ScenarioInput(technical=TechnicalInputs(n_units=6), dc_peak_load_mwe=6000.0)
    assert inp.resolved_contracted_total_mwe() == 6000.0


def test_contracted_power_per_unit_override():
    inp = ScenarioInput(technical=TechnicalInputs(n_units=6),
                        contracted_power_per_unit_mwe=800.0)
    assert inp.resolved_contracted_total_mwe() == 4800.0

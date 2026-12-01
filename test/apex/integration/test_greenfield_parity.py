"""Numeric parity test for the Greenfield scenario.

Validates the ported numeric engine against the APEX reference values for the
canonical case: 1000 MWe, 1 unit, USD2025, 5-yr construction, ITC 30% (forced to
section 48E -> 5-yr MACRS, the correct IRA treatment for new-nuclear ITC), 30-yr
PPA (RV auto 50%). The reference values come from the APEX workbook and are
cross-checked against the coupling agent.
"""

from __future__ import annotations

import apex
from apex.io.inputs import ScenarioInput, TechnicalInputs, TaxCreditInputs


def _canonical_inputs() -> ScenarioInput:
    return ScenarioInput(
        technical=TechnicalInputs(unit_capacity_mwe=1000.0, n_units=1,
                                  ppa_duration_yr=30, project_life_yr=60),
        tax=TaxCreditInputs(credit_type="ITC", itc_pct=0.30, ptc_section="45U"),
        dc_peak_load_mwe=1000.0,
        cop=5.2,
        dollar_year="USD2025",
        construction_duration_years=5,
        apply_multi_unit_saving=True,
    )


def test_greenfield_standard_modes_match_reference():
    # Correct IRA treatment: ITC -> §48E -> 5-yr MACRS (PVD 0.8429, ProFin 0.6943).
    # These are the legacy-v5-script values (the stale 0907 workbook's 71.50 used
    # the incorrect 15-yr schedule).
    r = apex.run_greenfield(_canonical_inputs())
    m = r.modes
    assert abs(m.mode1_lcoe_std - 68.98) < 0.15, m.mode1_lcoe_std
    assert abs(m.mode2_ppa_std - 72.12) < 0.15, m.mode2_ppa_std
    # Mode 3 full underwrite (VOM/fuel and PTC on nuclear generation); was 71.93
    # before VOM moved off the per-DC-MWh adder.
    assert abs(m.mode3_ppa_std - 71.81) < 0.10, m.mode3_ppa_std
    assert abs(m.mode4_ppa_std - 65.75) < 0.15, m.mode4_ppa_std


def test_greenfield_capital_chain_reference():
    r = apex.run_greenfield(_canonical_inputs())
    assert abs(r.occ_1st_unit_per_kwe - 6761.1) < 2.0, r.occ_1st_unit_per_kwe
    assert abs(r.tci_all_at_once_per_kwe - 7846.77) < 3.0, r.tci_all_at_once_per_kwe
    assert abs(r.capacity_factor - 0.927368) < 1e-5, r.capacity_factor
    assert abs(r.gcc_per_kwe - 110.0) < 0.01, r.gcc_per_kwe


def test_greenfield_compute_headless():
    m = apex.compute_lcoe(_canonical_inputs(), scenario="greenfield")
    assert abs(m.mode1_lcoe_std - 68.98) < 0.15


def test_greenfield_phased_modes_regression():
    # Phased (DCF) values for the correct 5-yr-MACRS production config. The DCF is
    # validated exactly against the legacy workbook under a 15-yr config
    # (test_dcf_phased_matches_legacy_reference); these lock the 5-yr outputs.
    m = apex.run_greenfield(_canonical_inputs()).modes
    assert abs(m.mode1_lcoe_phased - 68.56) < 0.15, m.mode1_lcoe_phased
    assert abs(m.mode2_ppa_phased - 71.80) < 0.15, m.mode2_ppa_phased
    assert abs(m.mode3_ppa_phased - 71.49) < 0.10, m.mode3_ppa_phased  # was 71.61
    assert abs(m.mode4_ppa_phased - 65.50) < 0.15, m.mode4_ppa_phased


def test_dcf_phased_matches_legacy_reference(monkeypatch):
    # Reproduce the legacy workbook's 15-yr-MACRS config and confirm the DCF
    # reproduces its phased values (the user's APEX Excel dump):
    #   Mode 1 71.05, Mode 2 74.57, Mode 4 67.72 -- legacy parity retained.
    # Mode 3 intentionally departs from the legacy workbook (74.36): VOM/fuel are
    # now charged on PPA-term nuclear generation rather than as a per-DC-MWh
    # adder (full-underwrite Mode 3), giving 74.24 under this config.
    # This is a regression lock, not an independent ATB validation.
    import apex.scenarios._engine as eng
    monkeypatch.setattr(eng, "FORCE_48E_ON_ITC", False)
    m = apex.run_greenfield(_canonical_inputs()).modes
    assert abs(m.mode1_lcoe_phased - 71.05) < 0.10, m.mode1_lcoe_phased
    assert abs(m.mode2_ppa_phased - 74.57) < 0.10, m.mode2_ppa_phased
    assert abs(m.mode3_ppa_phased - 74.24) < 0.10, m.mode3_ppa_phased
    assert abs(m.mode4_ppa_phased - 67.72) < 0.10, m.mode4_ppa_phased

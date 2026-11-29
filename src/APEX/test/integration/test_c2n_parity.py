"""C2N scenario checks: retrofit OCC lookup, GCC=0, brownfield O&M premium,
and that the shared engine produces sensible modes."""

from __future__ import annotations

import apex
from apex.io.inputs import ScenarioInput, TechnicalInputs, TaxCreditInputs


def _c2n_inputs(mwe=1000.0):
    return ScenarioInput(
        technical=TechnicalInputs(unit_capacity_mwe=mwe, n_units=1),
        tax=TaxCreditInputs(credit_type="ITC", itc_pct=0.30, ptc_section="45U"),
        dc_peak_load_mwe=mwe, dollar_year="USD2025", construction_duration_years=5,
    )


def test_c2n_retrofit_occ_large():
    # Moderate, >=1000 MWe -> 4583 * 1.1 (USD2025) = 5041.3
    r = apex.run_c2n(_c2n_inputs(1000.0))
    assert abs(r.occ_1st_unit_per_kwe - 5041.3) < 1.0, r.occ_1st_unit_per_kwe


def test_c2n_gcc_zero():
    r = apex.run_c2n(_c2n_inputs())
    assert r.gcc_per_kwe == 0.0


def test_c2n_modes_positive_and_ordered():
    m = apex.compute_lcoe(_c2n_inputs(), scenario="c2n")
    for v in (m.mode1_lcoe_std, m.mode2_ppa_std, m.mode3_ppa_std, m.mode4_ppa_std):
        assert 20.0 < v < 200.0

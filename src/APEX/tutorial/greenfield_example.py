"""Generate a greenfield APEX example workbook.

Run from the repository root:

    python tutorial/greenfield_example.py
"""

from __future__ import annotations

import apex
from apex.io.inputs import ScenarioInput, TechnicalInputs, TaxCreditInputs


def main() -> None:
    inp = ScenarioInput(
        technical=TechnicalInputs(unit_capacity_mwe=1000.0, n_units=1),
        tax=TaxCreditInputs(credit_type="ITC", itc_pct=0.30),
    )
    print("APEX version:", apex.__version__)
    print("Unit capacity (MWe):", inp.technical.unit_capacity_mwe)
    print("PPA term (yr):", inp.technical.ppa_duration_yr)
    print("Resolved residual value %:", inp.resolved_residual_value_pct())

    result = apex.run_greenfield(
        inp,
        out_path="PPA_Greenfield_example.xlsx",
    )
    print("Mode 1 LCOE ($/MWh):", result.modes.mode1_lcoe_std)


if __name__ == "__main__":
    main()

"""Generate Primary and Secondary reliability example workbooks.

Run from the repository root:

    python tutorial/apex/reliability_example.py
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import apex
from apex.reliability import ReliabilityInputs


def main() -> None:
    for role in ("Primary", "Secondary"):
        inp = ReliabilityInputs(nuclear_role=role, peak_demand_mw=1000,
                                reactor_size_mw=100, grid_import_capacity_mw=300,
                                diesel_total_capacity_mw=100,
                                project_duration_years=20)
        print(f"\n--- {role} ---")
        print("APEX version:", apex.__version__)
        print("Peak demand (MW):", inp.peak_demand_mw)
        print("Nuclear capacity required (MW):", inp.nuclear_capacity_required_mw())
        print("Base units needed:", inp.base_units_needed())
        print("Full-load units (ceil D/S):", inp.num_units())
        print("Project months:", inp.num_months())
        path = apex.run_reliability(inp, out_path=f"Reliability_{role.lower()}.xlsx")
        print("Wrote", path)


if __name__ == "__main__":
    main()

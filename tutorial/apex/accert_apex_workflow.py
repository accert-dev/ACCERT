"""Run ACCERT on the AP1000 example and price the result with APEX.

Pass an existing ACCERT post-process CSV to skip the ACCERT run:

    python tutorial/apex/accert_apex_workflow.py AP1000_post_20261110_101500.csv
"""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from apex.integration.accert import (
    build_apex_input,
    check_scenario,
    print_result,
    read_accert_occ,
    run_accert,
    run_apex,
)


def main():
    here = Path(__file__).resolve().parent
    output_dir = here / "outputs" / "ap1000_accert_apex"
    output_dir.mkdir(parents=True, exist_ok=True)

    if len(sys.argv) > 1:
        post_csv = Path(sys.argv[1])
    else:
        post_csv = run_accert(REPO_ROOT / "tutorial" / "accert" / "AP1000.son", output_dir)

    data = build_apex_input(post_csv, here / "AP1000.apex.json")
    electric_mw = read_accert_occ(post_csv)["electric_mw"]
    for message in check_scenario(data, "greenfield", electric_mw):
        print(f"WARNING: {message}")
    with open(output_dir / "apex_input.json", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    result = run_apex(data, "greenfield", str(output_dir / "AP1000_APEX.xlsx"))
    print(f"\nACCERT OCC from {post_csv.name}")
    print_result(result)
    print(f"\nResults written to {output_dir}")


if __name__ == "__main__":
    main()

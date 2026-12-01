"""apex.reliability - multi-unit power-supply reliability/availability calculator.

A SEPARATE concern from PPA/LCOE pricing: it emits its own Excel workbook. Kept as
an independent subpackage (mirroring how ACCERT keeps crt/ and necost/ separate) so
reliability and pricing evolve without entangling.

    from apex.reliability import ReliabilityInputs, run_reliability
    run_reliability(ReliabilityInputs(peak_demand_mw=1000), "Reliability.xlsx")
"""

from apex.reliability.inputs import (
    PRIMARY,
    ROLES,
    SECONDARY,
    ReliabilityInputs,
    normalize_role,
)
from apex.reliability.report import (
    ReliabilityReportOptions,
    build_reliability_workbook,
)


def run_reliability(inputs: ReliabilityInputs, out_path: str | None = None,
                    *, options: ReliabilityReportOptions | None = None) -> str:
    """Build the standalone reliability workbook; returns the output path.

    Defaults to a version-stamped name (APEX_Reliability_v<version>.xlsx).
    """
    from apex.reliability.report import DEFAULT_OUTPUT

    return build_reliability_workbook(inputs, out_path or DEFAULT_OUTPUT,
                                      options=options)


__all__ = [
    "PRIMARY",
    "ROLES",
    "SECONDARY",
    "ReliabilityInputs",
    "ReliabilityReportOptions",
    "build_reliability_workbook",
    "normalize_role",
    "run_reliability",
]
"""Coal-to-nuclear (C2N) scenario.

C2N differs from Greenfield in three places; the remaining financing and
pricing chain is shared through ``apex.scenarios._engine``.

1. OCC uses the retrofit lookup derived from INL/RPT-22-67964 rather than
   a Greenfield scaling law.
2. GCC defaults to $0/kWe because the existing site is grid-connected.
3. Internal total O&M, VOM, and fuel include a 1.1 brownfield premium.

Reference: APEX Technical Documentation,
§9 Coal-to-Nuclear Scenario Extension (§9.1 C2N Modifications).
"""

from __future__ import annotations

from dataclasses import replace

from apex.core import plant
from apex.core.occ import dollar_multiplier
from apex.io.inputs import ScenarioInput
from apex.io.results import ModeResults, ScenarioResult
from apex.scenarios import _engine


C2N_BROWNFIELD_PREMIUM = 1.1  # Hansen et al. 2022

_PHASED_NOTE = (
    "Phased modes computed by the shared 100-column annual DCF engine "
    "(core/dcf.py; 60-year operating life per unit), validated against the legacy workbook."
)


def _occ_1st(inp: ScenarioInput) -> float:
    """Return first-unit C2N OCC in $/kWe."""
    enabled, value = inp.overrides.occ
    if enabled:
        # External OCC is already USD2025 and is not re-escalated.
        return value

    p = inp.technical.unit_capacity_mwe
    mult = dollar_multiplier(inp.dollar_year)

    if inp.occ_assumption == "Conservative":
        base = 6177.0 if p >= 1000 else 7525.0
    else:
        base = 4583.0 if p >= 1000 else 6020.0

    return base * mult


def _om_components(
    inp: ScenarioInput,
) -> tuple[float, float, float]:
    """Return C2N total O&M, VOM, and fuel in $/MWh.

    Internal costs include the C2N brownfield premium. When external FOM
    is enabled, total O&M is reverse-calculated from external FOM and
    resolved VOM. Fuel does not enter that reverse calculation.
    """
    p = inp.technical.unit_capacity_mwe
    n = inp.technical.n_units
    mult = dollar_multiplier(inp.dollar_year)

    if inp.overrides.vom[0]:
        vom = inp.overrides.vom[1]
    else:
        vom_base = (
            2.8
            if inp.om_projection == "Conservative"
            else 2.6
        )
        vom = vom_base * C2N_BROWNFIELD_PREMIUM * mult

    if inp.overrides.fuel[0]:
        fuel = inp.overrides.fuel[1]
    else:
        fuel_base = (
            12.1
            if inp.om_projection == "Conservative"
            else 11.0
        )
        fuel = fuel_base * C2N_BROWNFIELD_PREMIUM * mult

    if inp.overrides.fom[0]:
        cf = plant.capacity_factor(inp.technical)
        est_total_om = (
            inp.overrides.fom[1] / (8.760 * cf)
            + vom
        )
    else:
        total_om_base = (
            248.6 * p**-0.305
            if inp.om_projection == "Conservative"
            else 181.0 * p**-0.28
        )
        est_total_om = (
            total_om_base
            * (0.53 / n + 0.47)
            * C2N_BROWNFIELD_PREMIUM
            * mult
        )

    return est_total_om, vom, fuel


def _evaluate(
    inp: ScenarioInput,
) -> tuple[ModeResults, dict[str, float]]:
    """Evaluate C2N using the shared pricing engine."""
    occ_1st = _occ_1st(inp)
    gcc = (
        inp.overrides.gcc[1]
        if inp.overrides.gcc[0]
        else 0.0
    )
    est_total_om, vom, fuel = _om_components(inp)

    return _engine.evaluate_from_components(
        inp,
        occ_1st=occ_1st,
        gcc=gcc,
        est_total_om_mwh=est_total_om,
        vom_mwh=vom,
        fuel_mwh=fuel,
    )


def compute(inp: ScenarioInput) -> ModeResults:
    """Return headless numeric C2N pricing results."""
    modes, _ = _evaluate(inp)
    return modes


def build(
    inp: ScenarioInput,
    out_path: str | None = None,
) -> ScenarioResult:
    """Evaluate C2N and optionally write a summary workbook."""
    modes, extras = _evaluate(inp)

    result = ScenarioResult(
        modes=modes,
        occ_1st_unit_per_kwe=extras["occ_1st_unit_per_kwe"],
        effective_avg_occ_per_kwe=extras[
            "effective_avg_occ_per_kwe"
        ],
        tci_all_at_once_per_kwe=extras[
            "tci_all_at_once_per_kwe"
        ],
        capacity_factor=extras["capacity_factor"],
        total_cap_mwe=extras["total_cap_mwe"],
        gcc_per_kwe=extras["gcc_per_kwe"],
        xlsx_path=None,
        notes=(_PHASED_NOTE,),
    )

    if out_path:
        from apex.reporting.writer import write_summary_workbook

        write_summary_workbook(
            inp,
            result,
            "c2n",
            out_path,
        )
        result = replace(result, xlsx_path=out_path)

    return result
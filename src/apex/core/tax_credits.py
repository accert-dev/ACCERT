"""Tax-credit handling: effective ITC, MACRS-section selection, ProFinFactor,
effective levelized PTC.

Reference: APEX Technical Documentation,
§2.5 Project Finance Factor (ProFinFactor), §2.7 Tax Credits: ITC and PTC.

Correct IRA MACRS treatment (confirmed):
    Section   Credit type              MACRS
    §45U      existing-nuclear PTC     15-year
    §45Y      new-nuclear PTC          5-year
    §48E      new-nuclear ITC          5-year

So ITC always maps to §48E -> 5-yr MACRS (PVD ~0.843 at WACC_nom 6.458% ->
ProFinFactor 0.6943 -> Mode 1 ~68.98), per the APEX manual. An earlier workbook
that applied 15-yr MACRS to ITC (PVD 0.6363 -> 71.50) was incorrect.

ProFinFactor = (1 - tax*PVD*(1 - 0.5*ITC) - ITC)/(1 - tax).
"""

from __future__ import annotations

from apex.io.inputs import TaxCreditInputs
from apex.core.constants import MACRS_15YR, MACRS_5YR


def effective_itc_rate(tax: TaxCreditInputs) -> float:
    """Effective ITC rate = itc_pct when credit_type is ITC, else 0."""
    return tax.itc_pct if tax.credit_type == "ITC" else 0.0


def effective_section(tax: TaxCreditInputs, force_48e_on_itc: bool = True) -> str:
    """Resolve the effective IRA section. ITC -> §48E (new-nuclear ITC, 5-yr MACRS);
    otherwise the manual PTC section (§45U existing -> 15-yr, §45Y new -> 5-yr).
    force_48e_on_itc defaults True (correct IRA treatment)."""
    if force_48e_on_itc and tax.credit_type == "ITC":
        return "48E"
    return tax.ptc_section


def macrs_schedule_for(section: str) -> tuple[float, ...]:
    """45U -> 15-yr MACRS; 45Y / 48E -> 5-yr MACRS."""
    return MACRS_15YR if section == "45U" else MACRS_5YR


def resolved_schedule(tax: TaxCreditInputs, force_48e_on_itc: bool = True) -> tuple[float, ...]:
    """Return the MACRS schedule to use.

    If tax.macrs_schedule is a manual override ("15-year"/"5-year"), use it
    directly. Otherwise ("auto") apply the IRA rule via the effective section."""
    if tax.macrs_schedule == "15-year":
        return MACRS_15YR
    if tax.macrs_schedule == "5-year":
        return MACRS_5YR
    return macrs_schedule_for(effective_section(tax, force_48e_on_itc))


def profin_factor(tax_rate: float, pvd: float, itc_eff: float) -> float:
    """NREL ITC basis-adjustment ProFinFactor:
    (1 - [tax * PVD * (1 - 0.5*ITC)] - ITC) / (1 - tax)."""
    return (1 - (tax_rate * pvd * (1 - 0.5 * itc_eff)) - itc_eff) / (1 - tax_rate)


def raw_ptc(tax: TaxCreditInputs) -> float:
    """Raw statutory PTC ($/MWh) = ptc_dollar_per_mwh when credit_type is PTC, else 0."""
    return tax.ptc_dollar_per_mwh if tax.credit_type == "PTC" else 0.0


def effective_levelized_ptc(raw_ptc_value: float, tax_rate: float,
                            crf_target: float, crf_10yr: float) -> float:
    """10-yr after-tax PTC normalized to a target horizon's pre-tax price:
    (raw_ptc/(1-tax)) * (crf_target / crf_10yr)."""
    return (raw_ptc_value / (1 - tax_rate)) * (crf_target / crf_10yr)

"""Financing math: WACC trio, capital-recovery factor, fixed-charge rate.

Reference: APEX Technical Documentation,
§2.1 Weighted Average Cost of Capital, §2.3 Capital Recovery Factor,
§2.6 Fixed Charge Rate.

Validated against the APEX reference values (1000 MWe, 80/20, Rd 7.5%, Re 10%,
eq prem 2%, tax 25.7%, infl 2.5%):
    wacc_op_nominal   = 6.46%
    wacc_con_nominal  = 6.86%
    wacc_real_op      = 3.86%
    CRF(real, 60yr)   = 4.30%
    CRF(real, 30yr)   = 5.69%
"""

from __future__ import annotations

from apex.io.inputs import FinancialInputs


def wacc(fin: FinancialInputs) -> tuple[float, float, float]:
    """Return (wacc_op_nominal, wacc_construction_nominal, wacc_real_operational).

    Formulas:
      op_nom  = debt*Rd*(1-tax) + equity*Re
      con_nom = debt*Rd*(1-tax) + equity*(Re + equity_premium)
      real_op = (1+op_nom)/(1+inflation) - 1
    """
    op_nom = fin.debt_share * fin.r_debt * (1 - fin.tax_rate) + fin.equity_share * fin.r_equity
    con_nom = (fin.debt_share * fin.r_debt * (1 - fin.tax_rate)
               + fin.equity_share * (fin.r_equity + fin.equity_premium))
    real_op = (1 + op_nom) / (1 + fin.inflation) - 1
    return op_nom, con_nom, real_op


def crf(rate: float, n_years: int) -> float:
    """Capital Recovery Factor = r / (1 - (1+r)^-n).

    Equivalent to Excel -PMT(rate, n, 1). Returns 1/n when rate == 0.
    """
    if rate == 0:
        return 1.0 / n_years
    return rate / (1 - (1 + rate) ** (-n_years))


def fcr(crf_value: float, profin_factor: float) -> float:
    """Effective Fixed Charge Rate = CRF * ProFinFactor (NREL tax-shield mechanics)."""
    return crf_value * profin_factor

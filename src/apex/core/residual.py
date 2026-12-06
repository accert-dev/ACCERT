"""Residual value (lease-equivalent PPA pricing). Used ONLY by Modes 2 and 3.
The auto-rule (0.66 at 20-yr PPA, else 0.50) lives in
ScenarioInput.resolved_residual_value_pct(); these consume the resolved fraction.

Reference: APEX Technical Documentation,
§7 Residual Value Correction (§7.2 Residual Value Formulas).

Validated against the APEX reference value (TCI 7847 $/kWe, RV 50%, 30-yr, total 1000 MW):
    RV(tau)   = 7847 * 0.50 = 3923 $/kWe
    PV0[RV]   = 3923 * 1000 * 1000 / (1.03862^30) = 1259 M$
    TCI_net   = 7847 M$ - 1259 M$ = 6588 M$
"""

from __future__ import annotations


def rv_at_tau_per_kwe(tci_all_at_once_per_kwe: float, rv_pct: float) -> float:
    """Residual value in year-tau dollars ($/kWe) = TCI_all_at_once * RV%."""
    return tci_all_at_once_per_kwe * rv_pct


def pv0_rv_million(rv_tau_per_kwe: float, total_cap_mwe: float,
                   wacc_real_op: float, tau_years: int) -> float:
    """Present value at year 0 of the residual value (million $).
    (RV_tau * total_cap * 1000) discounted at the real operational WACC."""
    return (rv_tau_per_kwe * total_cap_mwe * 1000) / ((1 + wacc_real_op) ** tau_years) / 1e6


def tci_net_million(capex_all_at_once_million: float, pv0_rv_million_value: float) -> float:
    """Net capital the DC must cover (million $) = gross CapEx - PV0[RV]."""
    return capex_all_at_once_million - pv0_rv_million_value

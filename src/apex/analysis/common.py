"""Shared helpers for the APEX uncertainty-quantification and sensitivity tools.

The UQ and sensitivity tools (apex.analysis.uq, apex.analysis.sensitivity) treat
the deterministic APEX engine as a black box. They only import and call it:

  * apex.compute_lcoe(...)                      -- the public headless API
  * apex.scenarios._engine.evaluate_from_components(...)
        the one internal hook that lets a *sampled* first-unit (BOAK) OCC,
        total O&M and fuel flow through APEX's own learning-curve, multi-unit
        bulk-saving, construction-finance (CFF), phasing and residual-value
        mechanics -- exactly as a deterministic APEX run would. This is what the
        UQ step "apply the OCC distribution BEFORE the APEX multipliers, do not
        sample the final TCI directly" requires.

Baselines are the engine's canonical scenario defaults
(ScenarioInput.greenfield_defaults() / c2n_defaults()), or a scenario loaded
from JSON (load_base):
    Greenfield : 1000 MWe x 6 units, DC peak = 6000 MWe
    C2N        :  330 MWe x 3 units, DC peak = 1000 MWe
    Uprate     : separate tools (apex.analysis.uprate_uq / uprate_sensitivity)
                 using the standalone model apex.analysis.uprate_model, which
                 reproduces the numeric engine (scenarios/uprate.py).

"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace

import numpy as np


import apex
from apex.io.inputs import (ScenarioInput, TechnicalInputs, FinancialInputs,
                            ExternalOverrides, TaxCreditInputs)
from apex.scenarios import _engine
from apex.scenarios import c2n as _c2n
from apex.core import occ as _occ, om as _om, finance as _finance


# The five uncertain inputs the UQ tool samples (order used for correlations).
UQ_INPUTS = ("occ", "om", "fuel", "wacc", "duration")

MODES = ("mode1", "mode2", "mode3", "mode4")
MODE_LABELS = {
    "mode1": "Mode 1 - LCOE",
    "mode2": "Mode 2 - Two-Part PPA",
    "mode3": "Mode 3 - Shared-Risk PPA",
    "mode4": "Mode 4 - Mankala PPA",
}
# We report the PHASED prices (these are APEX's headline DCF values, manual DCF
# cells B9/B11/B13). The attribute name on apex's ModeResults for each mode:
_PHASED_ATTR = {
    "mode1": "mode1_lcoe_phased",
    "mode2": "mode2_ppa_phased",
    "mode3": "mode3_ppa_phased",
    "mode4": "mode4_ppa_phased",
}


# --------------------------------------------------------------------------- #
#  Baseline scenarios = the engine's canonical scenario defaults
# --------------------------------------------------------------------------- #
# Each analysis starts from ScenarioInput.greenfield_defaults() /
# c2n_defaults() -- the same case as the formula workbook (ITC, "One by one"
# phasing, DC peak, GCC, ...) -- so a standalone run reproduces a normal APEX run.
# Every value can be overridden per run with the CLI flags (the dashboard passes
# the deterministic sheet's values this way).
_DEFAULT_SCENARIOS = {
    "greenfield": ScenarioInput.greenfield_defaults,
    "c2n": ScenarioInput.c2n_defaults,
}


def default_scenario(scenario: str) -> ScenarioInput:
    """The engine's canonical default ScenarioInput for 'greenfield' or 'c2n'."""
    return _DEFAULT_SCENARIOS[scenario]()


# Plant-config view of the defaults (keys that `baseline()` treats as config).
BASELINE_CONFIG = {
    name: {
        "unit_capacity_mwe": d.technical.unit_capacity_mwe,
        "n_units": d.technical.n_units,
        "dc_peak_load_mwe": d.dc_peak_load_mwe,
        "construction_duration_years": d.construction_duration_years,
    }
    for name, d in ((n, f()) for n, f in _DEFAULT_SCENARIOS.items())
}


# Which overrides are consumed directly here (not handed to BASELINE_CONFIG).
# Everything else in `overrides` that matches a config key updates the config.
_SPECIAL_OVERRIDE_KEYS = {
    "capacity_over_dc_pct", "capacity_factor","credit_type", "itc_pct", "ptc_dollar_per_mwh",
    "ppa_duration_yr", "project_life_yr", "refuel_cycle_months",
    "refuel_outage_months", "unplanned_outage_frac",
    "debt_share", "r_debt", "r_equity", "equity_premium", "tax_rate", "inflation",
    "cop", "dollar_year", "gcc_dollar_per_kwe", "grid_price_per_mwh",
    "phasing_strategy", "phasing_interval_months", "apply_multi_unit_saving",
    "occ_assumption", "om_projection", "residual_value_pct",
    "dc_cost_of_capital_real", "dc_ownership_share",
    "occ_value", "fom_value", "vom_value", "fuel_value", "gcc_value",
}

_PHASING_CHOICES = {"all at once": "All at once", "two-phase": "Two-phase",
                    "three-phase": "Three-phase", "one by one": "One by one"}


def _canon_phasing(val) -> str:
    """Map a deterministic-sheet phasing label to the engine's literal."""
    key = str(val).strip().lower()
    if key in _PHASING_CHOICES:
        return _PHASING_CHOICES[key]
    # Tolerate minor variants (e.g. "serial" ~ one by one isn't a GF/C2N option).
    raise ValueError("phasing_strategy must be one of %s; got %r"
                     % (list(_PHASING_CHOICES.values()), val))


def _as_bool(val, default=True) -> bool:
    """Interpret a sheet value ('Yes'/'No'/'on'/'off'/True/1) as a bool."""
    if val is None:
        return default
    s = str(val).strip().lower()
    if s in ("yes", "y", "true", "on", "1"):
        return True
    if s in ("no", "n", "false", "off", "0", "none"):
        return False
    return default


def load_base(path, scenario: str) -> ScenarioInput:
    """Load a scenario JSON file as the starting point for UQ or sensitivity.

    Fields the file leaves out take the defaults of `scenario`, exactly as
    `apex greenfield --input` / `apex c2n --input` do."""
    from apex.io.config import load_scenario

    return load_scenario(path, scenario=scenario)


def baseline(scenario: str, overrides: dict | None = None,
             base: ScenarioInput | None = None) -> ScenarioInput:
    """Return the baseline ScenarioInput for 'greenfield' or 'c2n', with ALL
    propagated deterministic inputs applied.

    `base` is the starting scenario (for example one loaded from JSON with
    `load_base`); when omitted, the scenario's canonical defaults are used.
    `overrides` are applied on top of it.

    `overrides` may carry any of the plant-config keys (unit_capacity_mwe /
    n_units / dc_peak_load_mwe / construction_duration_years) PLUS the full set
    of deterministic inputs propagated from the PPA sheet (financial, tax,
    phasing, O&M/OCC assumptions, grid price, etc.). Only keys whose value is not
    None are applied, so unset flags fall back to the engine/config defaults.

    Special keys handled here:
      * capacity_over_dc_pct -- NPP nameplate sized as a PERCENT ABOVE the DC
        peak load (never below). DC peak held FIXED. Ignored when unit_capacity_mwe
        is also given explicitly (a direct capacity wins).
      * credit_type / itc_pct / ptc_dollar_per_mwh -- energy-policy tax credit.
      * phasing_strategy / phasing_interval_months / apply_multi_unit_saving.
      * occ_assumption / om_projection -- cost-assumption selectors.
      * financial (debt_share, r_debt, r_equity, equity_premium, tax_rate,
        inflation), technical (refuel_*, unplanned_outage_frac, project_life_yr,
        ppa_duration_yr), and scenario-level (cop, dollar_year, gcc_dollar_per_kwe,
        grid_price_per_mwh, residual_value_pct, dc_cost_of_capital_real,
        dc_ownership_share)."""
    if scenario not in BASELINE_CONFIG:
        raise ValueError("numeric baseline only exists for 'greenfield'/'c2n'; got %r" % scenario)
    canon = base if base is not None else default_scenario(scenario)
    cfg = {
        "unit_capacity_mwe": canon.technical.unit_capacity_mwe,
        "n_units": canon.technical.n_units,
        "dc_peak_load_mwe": canon.dc_peak_load_mwe,
        "construction_duration_years": canon.construction_duration_years,
    }
    ov = {k: v for k, v in (overrides or {}).items() if v is not None}

    # vintage_mult is NOT a ScenarioInput field (the engine resolves vintage from
    # the dollar-year string). It is carried separately by the callers via
    # resolve_vintage_mult(); drop it here so it never leaks into ScenarioInput.
    ov.pop("vintage_mult", None)

    # occ_1st is the LEARNING-PRESERVING OCC override: a user typing a literal
    # over the 1st-unit OCC cell (B67) means "use this as the 1st-of-a-kind OCC and
    # let the engine apply its normal multi-unit learning + phasing", exactly like
    # the deterministic sheet. It must NOT become an ExternalOverrides.occ (that flat
    # path collapses multi-unit learning to 1.0 and inflates the price). So, like
    # vintage_mult, it is carried separately by the callers (threaded into
    # evaluate_deterministic / the sampled-modes path as occ_1st) and dropped here so
    # overrides.occ stays (False, 0.0) and learning stays ON. (The genuine ACCERT
    # flat interface, EXT_OCC_ENABLED="Yes", still uses occ_value -> overrides.occ.)
    ov.pop("occ_1st", None)

    # total_om_value and wacc_real_value are AS-TYPED overrides of cells that are
    # normally FORMULAS on the deterministic sheet (B85 Total O&M, B28 real WACC).
    # The user's rule: if a user types a literal over such a cell, treat the typed
    # value as THE value for that cell and ignore the cell's equation. These cannot
    # be ScenarioInput fields (total O&M is derived by the engine from the O&M
    # projection; real WACC is derived from the nominal rates), so - like occ_1st
    # and vintage_mult - they are popped here and carried separately by the callers:
    #   * total_om_value  -> threaded into evaluate_deterministic as the engine's
    #                        est_total_om_mwh DIRECTLY (not decomposed into B88+B86).
    #   * wacc_real_value -> back-solved through fin_for_target_wacc so the real WACC
    #                        equals the typed value everywhere downstream.
    ov.pop("total_om_value", None)
    ov.pop("wacc_real_value", None)

    # learning_rate_value is an AS-TYPED override of the Learning Rate cell (a gray
    # FORMULA =0.145*P^-0.083 on the deterministic sheet). The engine always
    # re-derives the learning rate from capacity (scenarios/_engine.py), so it
    # cannot be a ScenarioInput field; like the other as-typed overrides it is
    # popped here and carried separately into evaluate_deterministic, which applies
    # it by temporarily rebinding apex.core.occ.learning_rate for the engine call
    # (no src/apex edit). It is the learning rate as a FRACTION (e.g. 0.0817).
    ov.pop("learning_rate_value", None)

    # Pull out the keys this function consumes specially; the remainder that match
    # BASELINE_CONFIG keys update the plant config.
    special = {k: ov.pop(k) for k in list(ov) if k in _SPECIAL_OVERRIDE_KEYS}
    cfg.update({k: v for k, v in ov.items() if k in cfg})

    unit_mwe = float(cfg["unit_capacity_mwe"])
    n_units = int(cfg["n_units"])
    dc_peak = cfg["dc_peak_load_mwe"]
    dc_peak_eff = dc_peak if dc_peak is not None else unit_mwe * n_units

    # capacity_over_dc_pct only bites when a direct unit capacity was NOT given
    # (a direct B3 capacity is the authoritative propagated value).
    cap_pct = special.get("capacity_over_dc_pct")
    if cap_pct is not None and "unit_capacity_mwe" not in ov and float(cap_pct) != 0.0:
        pct = float(cap_pct)
        if pct < 0:
            raise ValueError("capacity_over_dc_pct must be >= 0 (nameplate is never "
                             "below DC peak); got %r" % cap_pct)
        total_nameplate = dc_peak_eff * (1.0 + pct / 100.0)
        unit_mwe = total_nameplate / n_units
        dc_peak = dc_peak_eff

    # ---- TechnicalInputs (propagated where provided) ----
    # NOTE: construction_duration_years is a ScenarioInput field, not a
    # TechnicalInputs field; it is applied below from cfg (propagated via --construction-years).
    tech_kw = dict(unit_capacity_mwe=unit_mwe, n_units=n_units)
    for key in ("refuel_cycle_months", "refuel_outage_months",
                "unplanned_outage_frac", "project_life_yr", "ppa_duration_yr"):
        if key in special:
            tech_kw[key] = special[key]
    tech = replace(canon.technical, **tech_kw)

    # If a capacity-factor override was provided from the deterministic PPA sheet,
    # rebuild the technical inputs so the resulting capacity factor matches it.
    # tech_for_target_cf never produces a negative unplanned-outage fraction (which
    # main's input validation rejects): at or above the refuelling-limited CF --
    # e.g. a sheet with zero unplanned outage, whose CF arrives rounded to 6
    # decimals -- it shortens the refuelling outage instead. Same CF either way.
    cf_target = special.get("capacity_factor")
    if cf_target is not None:
        tech = tech_for_target_cf(tech, float(cf_target))

    # ---- FinancialInputs (propagated where provided) ----
    fin_kw = {}
    for key in ("debt_share", "r_debt", "r_equity", "equity_premium",
                "tax_rate", "inflation"):
        if key in special:
            fin_kw[key] = float(special[key])
    if "debt_share" in fin_kw and "equity_share" not in fin_kw:
        fin_kw["equity_share"] = 1.0 - fin_kw["debt_share"]
    fin = replace(canon.financial, **fin_kw)

    # ---- TaxCreditInputs (canonical default unless the run sets a credit) ----
    credit_type = special.get("credit_type")
    tax = canon.tax
    if credit_type is not None:
        if str(credit_type).strip().lower() == "none":
            tax = replace(canon.tax, credit_type="None")
        else:
            ct = str(credit_type).strip().upper()
            if ct not in ("ITC", "PTC"):
                raise ValueError("credit_type must be 'ITC', 'PTC', or None; got %r" % credit_type)
            tax = replace(canon.tax, credit_type=ct)
    tax_kw = {}
    if special.get("itc_pct") is not None:
        tax_kw["itc_pct"] = float(special["itc_pct"])
    if special.get("ptc_dollar_per_mwh") is not None:
        tax_kw["ptc_dollar_per_mwh"] = float(special["ptc_dollar_per_mwh"])
    if tax_kw:
        tax = replace(tax, **tax_kw)

    # ---- ScenarioInput assembly (on top of the canonical defaults) ----
    kw = dict(
        technical=tech,
        financial=fin,
        tax=tax,
        dc_peak_load_mwe=dc_peak,
        construction_duration_years=int(cfg["construction_duration_years"]),
    )
    if special.get("cop") is not None:
        kw["cop"] = float(special["cop"])
    if special.get("dollar_year") is not None:
        kw["dollar_year"] = str(special["dollar_year"])
    if special.get("gcc_dollar_per_kwe") is not None:
        kw["gcc_dollar_per_kwe"] = float(special["gcc_dollar_per_kwe"])
    if special.get("grid_price_per_mwh") is not None:
        kw["grid_price_per_mwh"] = float(special["grid_price_per_mwh"])
    if special.get("residual_value_pct") is not None:
        kw["residual_value_pct"] = float(special["residual_value_pct"])
    if special.get("dc_cost_of_capital_real") is not None:
        kw["dc_cost_of_capital_real"] = float(special["dc_cost_of_capital_real"])
    if special.get("dc_ownership_share") is not None:
        kw["dc_ownership_share"] = float(special["dc_ownership_share"])
    if special.get("phasing_strategy") is not None:
        kw["phasing_strategy"] = _canon_phasing(special["phasing_strategy"])
    if special.get("phasing_interval_months") is not None:
        kw["phasing_interval_months"] = int(special["phasing_interval_months"])
    if special.get("apply_multi_unit_saving") is not None:
        kw["apply_multi_unit_saving"] = _as_bool(special["apply_multi_unit_saving"])
    if special.get("occ_assumption") is not None:
        kw["occ_assumption"] = str(special["occ_assumption"]).strip().title()
    if special.get("om_projection") is not None:
        kw["om_projection"] = str(special["om_projection"]).strip().title()

    # ---- Flat cost-component overrides (ExternalOverrides coupling surface) ----
    # Mirror a user typing a literal directly into a deterministic-sheet cost cell:
    #   occ_value  <- B67 (OCC 1st unit, $/kWe)   -> overrides.occ
    #   fom_value  <- B88 (fixed O&M, $/kW-yr)     -> overrides.fom
    #   vom_value  <- B86 (variable O&M, $/MWh)    -> overrides.vom
    #   fuel_value <- B87 (fuel, $/MWh)            -> overrides.fuel
    # When enabled, the engine bypasses its own formula for that component (and, for
    # OCC, collapses learning + multi-unit factors to 1) and stamps the flat value
    # for every unit. A flat override is applied AS ENTERED - it is NOT multiplied by
    # the cost-vintage factor (the sheet value the user typed already reflects the
    # vintage), matching the sheet formulas =IF(EXT_*_ENABLED="Yes", EXT_*_VALUE,
    # <equation>*vintage). Set only when at least one override is given, so otherwise
    # the engine formula stands. (occ_value/fom_value also cover the legacy
    # EXT_OCC_VALUE / EXT_FOM_VALUE interface cells.)
    occ_ov = special.get("occ_value")
    fom_ov = special.get("fom_value")
    vom_ov = special.get("vom_value")
    fuel_ov = special.get("fuel_value")
    gcc_ov = special.get("gcc_value")      # B60 direct edit / EXT_GCC_ENABLED
    # Flags replace only the overrides they name; any other override already in
    # the starting scenario (e.g. from a JSON file) is kept.
    given = {name: (True, float(value)) for name, value in (
        ("occ", occ_ov), ("fom", fom_ov), ("vom", vom_ov),
        ("fuel", fuel_ov), ("gcc", gcc_ov)) if value is not None}
    if given:
        kw["overrides"] = replace(canon.overrides, **given)
    return replace(canon, **kw)


def add_baseline_args(parser):
    """Add the shared baseline-plant override flags to an argparse parser.

    These flags carry EVERY deterministic input that can be propagated from the
    PPA sheet into a UQ / sensitivity run, so that changing any of them on the
    deterministic sheet and pressing Refresh is reflected in the results. Unset
    flags fall back to the engine/config defaults."""
    g = parser.add_argument_group(
        "baseline plant", "override the reference plant (falls back to BASELINE_CONFIG)")
    g.add_argument("--scenarios", nargs="+", choices=list(BASELINE_CONFIG),
                   default=list(BASELINE_CONFIG),
                   help="which scenarios to run (default: both)")
    # Technical / sizing
    g.add_argument("--mwe", type=float, default=None, help="per-unit capacity P (MWe), B3")
    g.add_argument("--units", type=int, default=None, help="number of units N, B4")
    g.add_argument(
    "--capacity-factor",
    dest="capacity_factor",
    type=float,
    default=None,
    help="target capacity factor as a fraction (e.g. 0.90), PPA cell B10",)
    g.add_argument("--dc-peak", dest="dc_peak", type=float, default=None,
                   help="data-center peak load (MWe), B14; omit for auto")
    g.add_argument("--construction-years", dest="construction_years", type=int,
                   default=None, help="construction duration per unit (years), B61")
    g.add_argument("--capacity-over-dc-pct", dest="capacity_over_dc_pct",
                   type=float, default=None,
                   help="NPP nameplate as a PERCENT above the (fixed) DC peak load; "
                        "only used when --mwe is NOT given. Must be >= 0.")
    g.add_argument("--refuel-cycle-months", dest="refuel_cycle_months", type=int,
                   default=None, help="refueling cycle length (months), B6")
    g.add_argument("--refuel-outage-months", dest="refuel_outage_months", type=int,
                   default=None, help="refueling outage length (months), B7")
    g.add_argument("--unplanned-outage-frac", dest="unplanned_outage_frac",
                   type=float, default=None, help="unplanned outage fraction, B8")
    g.add_argument("--project-life-yr", dest="project_life_yr", type=int,
                   default=None, help="project lifetime (years), B11")
    g.add_argument("--ppa-duration-yr", dest="ppa_duration_yr", type=int,
                   default=None, help="PPA contract duration (years), B12")
    g.add_argument("--cop", type=float, default=None,
                   help="cooling coefficient of performance, B15")
    # Financial
    g.add_argument("--debt-share", dest="debt_share", type=float, default=None,
                   help="debt share, B19 (equity share auto = 1 - debt share)")
    g.add_argument("--r-debt", dest="r_debt", type=float, default=None,
                   help="nominal cost of debt Rd, B21")
    g.add_argument("--r-equity", dest="r_equity", type=float, default=None,
                   help="nominal cost of equity Re, B22")
    g.add_argument("--equity-premium", dest="equity_premium", type=float,
                   default=None, help="equity premium during construction, B23")
    g.add_argument("--tax-rate", dest="tax_rate", type=float, default=None,
                   help="blended corporate tax rate, B24")
    g.add_argument("--inflation", type=float, default=None, help="nominal inflation, B25")
    g.add_argument("--wacc-real-value", dest="wacc_real_value", type=float, default=None,
                   help="AS-TYPED real operational WACC override, B28 direct edit; the "
                        "cell's formula (=((1+nominal)/(1+inflation))-1) is IGNORED and "
                        "this value is used as the real WACC everywhere (achieved by "
                        "backing it through the cost of equity, holding debt/tax/inflation "
                        "fixed). Propagates to the deterministic row AND the sensitivity "
                        "baseline/sweeps. UQ still SAMPLES WACC from its own anchors.")
    # Tax credits
    g.add_argument("--credit-type", dest="credit_type",
                   choices=["None", "ITC", "PTC"], default=None,
                   help="energy-policy tax credit, B41")
    g.add_argument("--itc-pct", dest="itc_pct", type=float, default=None,
                   help="effective ITC rate, B42")
    g.add_argument("--ptc-dollar-per-mwh", dest="ptc_dollar_per_mwh", type=float,
                   default=None, help="statutory PTC ($/MWh), B46")
    # Cost estimation / construction / phasing
    g.add_argument("--dollar-year", dest="dollar_year",
                   choices=["USD2022", "USD2025"], default=None,
                   help="cost vintage selection, B58")
    g.add_argument("--vintage-mult", dest="vintage_mult", type=float, default=None,
                   help="cost vintage multiplier override, B59 (auto from the "
                        "dollar year if unset)")
    g.add_argument("--gcc-dollar-per-kwe", dest="gcc_dollar_per_kwe", type=float,
                   default=None, help="base grid-connection cost ($/kWe), B60 basis")
    g.add_argument("--learning-rate", dest="learning_rate_value", type=float,
                   default=None,
                   help="AS-TYPED learning-rate override (fraction, e.g. 0.0817); "
                        "the Learning Rate cell's formula (=0.145*P^-0.083) is "
                        "IGNORED and the typed value is used in the engine's OCC "
                        "learning/phasing for the deterministic row, UQ det row and "
                        "sensitivity baseline/sweeps")
    g.add_argument("--phasing-strategy", dest="phasing_strategy", default=None,
                   help="multi-unit phasing strategy, B62 (All at once / Two-phase / "
                        "Three-phase / One by one)")
    g.add_argument("--phasing-interval-months", dest="phasing_interval_months",
                   type=int, default=None, help="phasing interval (months), B63")
    g.add_argument("--apply-multi-unit-saving", dest="apply_multi_unit_saving",
                   default=None, help="apply multi-unit saving (Yes/No), B65")
    g.add_argument("--occ-assumption", dest="occ_assumption", default=None,
                   help="OCC assumption (Moderate/Conservative), B66")
    g.add_argument("--om-projection", dest="om_projection", default=None,
                   help="O&M projection (Advanced/Moderate/Conservative), B84")
    # Flat cost-component overrides. These mirror a user typing a literal value
    # directly into the corresponding deterministic-sheet cell (B67 OCC, B88 fixed
    # O&M, B86 variable O&M, B87 fuel). Each is applied AS ENTERED - NOT scaled by
    # the cost-vintage factor - because the sheet value the user typed already
    # reflects the vintage. When set, the engine bypasses its own formula for that
    # component (and, for OCC, collapses learning + multi-unit factors to 1) and
    # stamps the value, so the UQ deterministic row AND the sensitivity baseline/
    # sweeps use it - exactly the propagation behaviour of every other input.
    g.add_argument("--occ-1st", dest="occ_1st", type=float, default=None,
                   help="first-of-a-kind OCC override ($/kWe), B67 direct edit; "
                        "used as the 1st-unit OCC with multi-unit LEARNING + phasing "
                        "KEPT ON (matches the deterministic sheet). Prefer this over "
                        "--occ-value for a direct B67 edit.")
    g.add_argument("--occ-value", dest="occ_value", type=float, default=None,
                   help="flat first-unit OCC override ($/kWe), EXT_OCC_VALUE (ACCERT "
                        "flat interface); stamps the value on EVERY unit with learning "
                        "OFF. Use only for EXT_OCC_ENABLED=\"Yes\", not a direct B67 edit")
    g.add_argument("--totom-value", dest="total_om_value", type=float, default=None,
                   help="AS-TYPED total O&M override ($/MWh), B85 direct edit; used "
                        "DIRECTLY as the engine's total O&M (est_total_om_mwh) with "
                        "variable O&M and fuel unchanged - exactly as the deterministic "
                        "sheet shows. Prefer this over --fom-value for a direct B85 edit "
                        "(decomposing B85 into fixed B88 + variable B86 does NOT reproduce "
                        "the sheet's phased PPA).")
    g.add_argument("--fom-value", dest="fom_value", type=float, default=None,
                   help="flat fixed-O&M override ($/kW-yr), B88/EXT_FOM_VALUE; "
                        "applied as entered (already vintage-multiplied)")
    g.add_argument("--vom-value", dest="vom_value", type=float, default=None,
                   help="flat variable-O&M override ($/MWh), B86; "
                        "applied as entered (already vintage-multiplied)")
    g.add_argument("--fuel-value", dest="fuel_value", type=float, default=None,
                   help="flat fuel-cost override ($/MWh), B87; "
                        "applied as entered (already vintage-multiplied)")
    g.add_argument("--gcc-value", dest="gcc_value", type=float, default=None,
                   help="flat grid-connection-cost override ($/kWe), B60 (a direct "
                        "edit or EXT_GCC_ENABLED); applied as entered, NOT "
                        "re-multiplied by the cost vintage")
    # Pricing / Mankala / residual value
    g.add_argument("--grid-price-per-mwh", dest="grid_price_per_mwh", type=float,
                   default=None, help="grid electricity price ($/MWh), Mode-3, B128/B130")
    g.add_argument("--residual-value-pct", dest="residual_value_pct", type=float,
                   default=None, help="residual value fraction of TCI, B30 (None=auto)")
    g.add_argument("--dc-cost-of-capital-real", dest="dc_cost_of_capital_real",
                   type=float, default=None, help="Mankala DC cost of capital (real)")
    g.add_argument("--dc-ownership-share", dest="dc_ownership_share", type=float,
                   default=None, help="Mankala DC ownership share")


# Every (override-key -> CLI attribute) mapping consumed by baseline(). The key
# is the dict key baseline() expects; the value is the argparse dest.
_OVERRIDE_ARG_MAP = {
    "unit_capacity_mwe": "mwe",
    "n_units": "units",
    "capacity_factor": "capacity_factor",
    "dc_peak_load_mwe": "dc_peak",
    "construction_duration_years": "construction_years",
    "capacity_over_dc_pct": "capacity_over_dc_pct",
    "refuel_cycle_months": "refuel_cycle_months",
    "refuel_outage_months": "refuel_outage_months",
    "unplanned_outage_frac": "unplanned_outage_frac",
    "project_life_yr": "project_life_yr",
    "ppa_duration_yr": "ppa_duration_yr",
    "cop": "cop",
    "debt_share": "debt_share",
    "r_debt": "r_debt",
    "r_equity": "r_equity",
    "equity_premium": "equity_premium",
    "tax_rate": "tax_rate",
    "inflation": "inflation",
    "credit_type": "credit_type",
    "itc_pct": "itc_pct",
    "ptc_dollar_per_mwh": "ptc_dollar_per_mwh",
    "dollar_year": "dollar_year",
    "vintage_mult": "vintage_mult",
    "gcc_dollar_per_kwe": "gcc_dollar_per_kwe",
    "phasing_strategy": "phasing_strategy",
    "phasing_interval_months": "phasing_interval_months",
    "apply_multi_unit_saving": "apply_multi_unit_saving",
    "occ_assumption": "occ_assumption",
    "om_projection": "om_projection",
    "occ_1st": "occ_1st",
    "total_om_value": "total_om_value",
    "wacc_real_value": "wacc_real_value",
    "learning_rate_value": "learning_rate_value",
    "occ_value": "occ_value",
    "fom_value": "fom_value",
    "vom_value": "vom_value",
    "fuel_value": "fuel_value",
    "gcc_value": "gcc_value",
    "grid_price_per_mwh": "grid_price_per_mwh",
    "residual_value_pct": "residual_value_pct",
    "dc_cost_of_capital_real": "dc_cost_of_capital_real",
    "dc_ownership_share": "dc_ownership_share",
}


def overrides_from_args(args) -> dict:
    """Collect baseline overrides from parsed CLI args (None => use config)."""
    return {key: getattr(args, dest, None)
            for key, dest in _OVERRIDE_ARG_MAP.items()}


UPRATE_NOTE = (
    "Uprate is not part of this run. Its uncertainty and sensitivity results come "
    "from separate tools (`apex uprate-uq` and `apex uprate-sensitivity`), which "
    "use the standalone model apex.analysis.uprate_model. That model reproduces the "
    "numeric engine (apex.scenarios.uprate / apex.run_uprate) for the scoped "
    "case: one PWR unit, EPU, 100 MWe uprate."
)


# --------------------------------------------------------------------------- #
#  Deterministic component extraction (per scenario), used to (a) build the
#  input distributions' anchor points and (b) supply the non-sampled pieces.
# --------------------------------------------------------------------------- #
def _gf_components(inp: ScenarioInput):
    return dict(
        occ_1st=_occ.occ_boak(inp),
        gcc=_occ.gcc_per_kwe(inp),
        total_om=_om.est_total_om(inp),
        vom=_om.vom_per_mwh(inp),
        fuel=_om.fuel_per_mwh(inp),
    )


def _c2n_components(inp: ScenarioInput):
    est, vom, fuel = _c2n._om_components(inp)
    gcc = 0.0 if not inp.overrides.gcc[0] else inp.overrides.gcc[1]
    return dict(occ_1st=_c2n._occ_1st(inp), gcc=gcc, total_om=est, vom=vom, fuel=fuel)


def components(scenario: str, inp: ScenarioInput) -> dict:
    """Deterministic cost components APEX would use for this scenario+inp."""
    if scenario == "greenfield":
        return _gf_components(inp)
    if scenario == "c2n":
        return _c2n_components(inp)
    raise ValueError(scenario)











# ---------------------------------------------------------------------------
# DISTRIBUTION-TYPE-DEPENDENT cost anchors.
# Anchors depend on the per-unit capacity class (P >= 1000 MWe vs < 1000 MWe)
# and on the selected distribution shape:
#   * Lognormal (OCC, O&M only): moderate (= median) + conservative only.
#       Greenfield OCC : capacity-scaled coefficients x cost-vintage factor
#       Greenfield O&M : capacity-scaled coefficients x (0.53/N+0.47) x vintage
#       C2N OCC        : step values by capacity class x vintage
#       C2N O&M        : Greenfield O&M coefficients x vintage x C2N premium
#   * Standard PERT / Broader PERT / Triangular: fixed (advanced, moderate,
#     conservative) reference values by capacity class (calibrated at the
#     USD2025 vintage baseline; rescaled when the vintage is overridden).
#   * Uniform: advanced + conservative only.
# WACC anchors (3.50 / 5.50 / 8.50 %) are the same in all scenarios.
#
# COST VINTAGE: every cost anchor (lognormal and fixed) carries the cost-vintage
# multiplier so that overriding it on the deterministic sheet propagates into the
# UQ and sensitivity results. `VINTAGE_BASELINE` (1.1) is the vintage the fixed
# reference tables are calibrated at; a custom vintage rescales them by
# vintage_mult / VINTAGE_BASELINE. See resolve_vintage_mult().
# ---------------------------------------------------------------------------

VINTAGE_MULT = 1.1         # default USD2025 cost-vintage factor
VINTAGE_BASELINE = 1.1     # vintage the fixed reference anchor tables are calibrated at


def resolve_vintage_mult(dollar_year, vintage_mult=None) -> float:
    """The cost-vintage multiplier to apply to all cost anchors / components.

    A user-supplied `vintage_mult` (e.g. an overridden deterministic-sheet value)
    wins; otherwise it falls back to the dollar-year selection (USD2025 -> 1.1,
    anything else -> 1.0). This is the single source of truth so that overriding
    the vintage propagates everywhere (lognormal anchors, fixed-table anchors,
    fuel anchors, and the deterministic components row)."""
    if vintage_mult is not None:
        return float(vintage_mult)
    return 1.1 if str(dollar_year) == "USD2025" else 1.0

# Capacity-dependent lognormal coefficients for OCC and O&M.
_OCC_MOD_COEF, _OCC_MOD_EXP = 18562.0, -0.16
_OCC_CON_COEF, _OCC_CON_EXP = 25110.0, -0.175
_OM_MOD_COEF, _OM_MOD_EXP = 181.0, -0.28
_OM_CON_COEF, _OM_CON_EXP = 248.6, -0.305

# FIXED three-point values for the non-lognormal shapes, by capacity class.
# Tuple = (advanced, moderate, conservative). Uniform uses (adv, con).
# Calibrated at the USD2025 vintage baseline (VINTAGE_BASELINE); a custom vintage
# rescales them by vintage_mult / VINTAGE_BASELINE.
#   PERT / Broader PERT / Triangular  ->  all three
#   Uniform                           ->  advanced + conservative (moderate None)
OCC_FIXED_ANCHORS = {
    "ge1000": (5250.0, 5750.0, 7750.0),
    "lt1000": (5500.0, 8000.0, 10000.0),
}
OM_FIXED_ANCHORS = {
    "ge1000": (17.37, 24.28, 28.44),
    "lt1000": (16.68, 19.29, 29.31),
}
# Fuel ($/MWh) three-point anchors (advanced, moderate, conservative) by class.
# Fuel has NO lognormal option; PERT/Tri use all three, Uniform uses advanced +
# conservative. Calibrated at the USD2025 vintage baseline: the moderate value
# 11.33 equals the deterministic fuel cost 10.30 (USD2022) x 1.1, as in C2N.
FUEL_FIXED_ANCHORS = {
    "ge1000": (10.01, 11.33, 12.43),
    "lt1000": (11.00, 12.10, 13.31),
}




# ---------------------------------------------------------------------------
# C2N anchors. Tuple = (advanced, moderate, conservative).
# ---------------------------------------------------------------------------
# (moderate, conservative) OCC base (unescalated) -> x vintage factor for the lognormal.
C2N_OCC_LOGNORMAL_BASE = {
    "ge1000": (4583.0, 6177.0),
    "lt1000": (6020.0, 7525.0),
}
C2N_OCC_FIXED_ANCHORS = {
    "ge1000": (4200.0, 4600.0, 6200.0),
    "lt1000": (4400.0, 6400.0, 8000.0),
}
# C2N O&M: Greenfield O&M coefficients x C2N premium x vintage.
C2N_OM_PREMIUM = 1.1
C2N_OM_FIXED_ANCHORS = {
    "ge1000": (19.11, 26.71, 31.28),
    "lt1000": (18.35, 21.22, 32.24),
}
C2N_FUEL_FIXED_ANCHORS = {
    "ge1000": (10.01, 11.33, 12.43),
    "lt1000": (11.00, 12.10, 13.31),
}





def _capacity_class(base_inp: ScenarioInput) -> str:
    """'ge1000' if per-unit capacity >= 1000 MWe else 'lt1000'."""
    return "ge1000" if base_inp.technical.unit_capacity_mwe >= 1000.0 else "lt1000"


def _om_unit_factor(n_units: int) -> float:
    """Multi-unit O&M scale factor (0.53/N + 0.47)."""
    n = max(int(n_units), 1)
    return 0.53 / n + 0.47


def _fixed_scale(vintage_mult: float) -> float:
    """Rescale factor for the fixed reference anchor tables, which are calibrated
    at the USD2025 vintage baseline. Returns vintage_mult / VINTAGE_BASELINE."""
    return float(vintage_mult) / VINTAGE_BASELINE


def _occ_lognormal(base_inp: ScenarioInput, scenario: str = "greenfield",
                   vintage_mult: float = VINTAGE_MULT) -> tuple[float, float]:
    """(moderate, conservative) OCC $/kWe for the lognormal, scaled by the
    cost-vintage multiplier (capacity-scaled for greenfield; step values for C2N)."""
    vm = float(vintage_mult)
    if scenario == "c2n":
        mod, con = C2N_OCC_LOGNORMAL_BASE[_capacity_class(base_inp)]
        return mod * vm, con * vm
    p = float(base_inp.technical.unit_capacity_mwe)
    return (_OCC_MOD_COEF * p ** _OCC_MOD_EXP * vm,
            _OCC_CON_COEF * p ** _OCC_CON_EXP * vm)


def _om_lognormal(base_inp: ScenarioInput, scenario: str = "greenfield",
                  vintage_mult: float = VINTAGE_MULT) -> tuple[float, float]:
    """(moderate, conservative) total O&M $/MWh for the lognormal, scaled by the
    cost-vintage multiplier (C2N adds the O&M premium)."""
    vm = float(vintage_mult)
    p = float(base_inp.technical.unit_capacity_mwe)
    uf = _om_unit_factor(base_inp.technical.n_units)
    prem = C2N_OM_PREMIUM if scenario == "c2n" else 1.0
    mod = _OM_MOD_COEF * p ** _OM_MOD_EXP * uf * vm * prem
    con = _OM_CON_COEF * p ** _OM_CON_EXP * uf * vm * prem
    return mod, con


def occ_anchors3(base_inp: ScenarioInput, dist: str = "Lognormal",
                 scenario: str = "greenfield",
                 vintage_mult: float = VINTAGE_MULT) -> tuple:
    """(Advanced, Moderate, Conservative) first-unit OCC $/kWe for `dist`.
    All anchors carry the cost-vintage multiplier (overridable)."""
    cls = _capacity_class(base_inp)
    if is_lognormal(dist):
        mod, con = _occ_lognormal(base_inp, scenario, vintage_mult)
        return (None, mod, con)
    table = C2N_OCC_FIXED_ANCHORS if scenario == "c2n" else OCC_FIXED_ANCHORS
    s = _fixed_scale(vintage_mult)
    adv, mod, con = (v * s for v in table[cls])
    if dist.strip().lower() == "uniform":
        return (adv, None, con)
    return (adv, mod, con)


def om_total_anchors3(base_inp: ScenarioInput, dist: str = "Lognormal",
                      scenario: str = "greenfield",
                      vintage_mult: float = VINTAGE_MULT) -> tuple:
    """(Advanced, Moderate, Conservative) total O&M $/MWh for `dist`.
    All anchors carry the cost-vintage multiplier (overridable)."""
    cls = _capacity_class(base_inp)
    if is_lognormal(dist):
        mod, con = _om_lognormal(base_inp, scenario, vintage_mult)
        return (None, mod, con)
    table = C2N_OM_FIXED_ANCHORS if scenario == "c2n" else OM_FIXED_ANCHORS
    s = _fixed_scale(vintage_mult)
    adv, mod, con = (v * s for v in table[cls])
    if dist.strip().lower() == "uniform":
        return (adv, None, con)
    return (adv, mod, con)


def fuel_anchors3(base_inp: ScenarioInput, dist: str = "Standard PERT",
                  scenario: str = "greenfield",
                  vintage_mult: float = VINTAGE_MULT) -> tuple:
    """(Advanced, Moderate, Conservative) fuel $/MWh for `dist` (no lognormal option).
    All anchors carry the cost-vintage multiplier (overridable)."""
    table = C2N_FUEL_FIXED_ANCHORS if scenario == "c2n" else FUEL_FIXED_ANCHORS
    s = _fixed_scale(vintage_mult)
    adv, mod, con = (v * s for v in table[_capacity_class(base_inp)])
    if dist.strip().lower() == "uniform":
        return (adv, None, con)
    return (adv, mod, con)



# WACC real three-point anchors (fraction): 3.50 / 5.50 / 8.50 %. These are the
# SAMPLED UQ anchors (WACC is uncertain in the UQ); the deterministic WACC is used
# only in the sensitivity analysis. Not capacity-dependent. PERT/Broader/Triangular
# use all three; Uniform uses adv + con.
WACC_FIXED_ANCHORS = (0.035, 0.055, 0.085)


def central_anchor(dist: str, anchors: tuple) -> float:
    """The representative central ('held at baseline') value for a shape+anchors.

    anchors = (advanced, moderate, conservative), where the slot a shape does not
    use is None. Lognormal -> median (moderate); PERT/Broader/Triangular ->
    mode (moderate); Uniform -> midpoint of advanced & conservative."""
    adv, mod, con = anchors
    d = dist.strip().lower()
    if d == "uniform":
        return (float(adv) + float(con)) / 2.0
    return float(mod)


def wacc_anchors3(dist: str = "Standard PERT") -> tuple:
    """(Advanced, Moderate, Conservative) real WACC (fraction) for `dist`
    (3.50/5.50/8.50 %). Uniform -> (advanced, None, conservative).
    WACC has no lognormal option."""
    adv, mod, con = WACC_FIXED_ANCHORS
    if dist.strip().lower() == "uniform":
        return (adv, None, con)
    return (adv, mod, con)


def learning_rate(scenario: str, base_inp: ScenarioInput) -> float:
    """The learning rate APEX uses for this scenario+plant (read-only reference).
    Greenfield uses APEX's capacity-based learning rate LR = 0.145 * P^-0.083;
    C2N has no greenfield-style multi-unit learning (reported as 0)."""
    if scenario == "c2n":
        return 0.0
    return float(_occ.learning_rate(base_inp.technical.unit_capacity_mwe))


# --------------------------------------------------------------------------- #
#  WACC: sample a target REAL WACC and back it out through the cost of equity,
#  holding debt rate, tax, inflation, premium and the debt/equity split fixed.
# --------------------------------------------------------------------------- #
def wacc_real(inp: ScenarioInput) -> float:
    return _finance.wacc(inp.financial)[2]


def fin_for_target_wacc(fin: FinancialInputs, target_real: float) -> FinancialInputs:
    """Return a FinancialInputs whose real operational WACC equals target_real,
    achieved by adjusting the cost of equity only.

    Used by the Monte Carlo WACC SAMPLING (evaluate_sampled): there the whole
    capital structure is meant to move with the sampled WACC, so shifting the cost
    of equity (and hence the nominal operational AND construction WACC with it) is
    the intended behaviour."""
    op_nom = (1 + target_real) * (1 + fin.inflation) - 1
    r_equity = (op_nom - fin.debt_share * fin.r_debt * (1 - fin.tax_rate)) / fin.equity_share
    return replace(fin, r_equity=r_equity)


def fin_for_typed_real_wacc(fin: FinancialInputs, target_real: float) -> FinancialInputs:
    """Return a FinancialInputs whose real operational WACC equals an AS-TYPED
    override of the deterministic-sheet real-WACC cell (B28), reproducing exactly
    what the sheet does when a user types a literal over B28's formula.

    On the sheet, overriding B28 changes ONLY the real WACC (which drives CRF/FCR,
    real discounting and the real residual PV); the NOMINAL operational WACC (B26)
    and NOMINAL construction WACC (B27) stay at their original formula values, so
    the construction finance factor (CFF), MACRS PVD and total capital investment
    are UNCHANGED. The engine, however, derives all three WACCs from one
    FinancialInputs via finance.wacc(), coupling them through the cost of equity and
    inflation. To decouple them the way the sheet does - hold the nominal rates,
    move only the real rate - the real WACC is retargeted by adjusting INFLATION
    (real = (1+op_nom)/(1+inflation) - 1) rather than the cost of equity, which
    keeps op_nom and con_nom (and thus CFF/PVD/TCI) exactly at the sheet values.

    This reproduces the sheet's phased PPA for Modes 1-3 exactly. Mode 4's BESS
    storage adder re-derives a blended NOMINAL rate from inflation internally
    (storage.py), so when storage is on the Mode-4 price differs from the sheet by a
    negligible amount (<0.1 $/MWh at an 8% WACC override); this residual is inherent
    to the black-box engine's coupling and cannot be removed without editing it."""
    op_nom = fin.debt_share * fin.r_debt * (1 - fin.tax_rate) + fin.equity_share * fin.r_equity
    inflation = (1 + op_nom) / (1 + float(target_real)) - 1
    return replace(fin, inflation=inflation)


# --------------------------------------------------------------------------- #
#  The engine call used by the Monte Carlo loop: inject a sampled BOAK OCC,
#  total O&M, fuel, construction duration and WACC; everything downstream
#  (learning, multi-unit, CFF, phasing, residual) is APEX's own math.
# --------------------------------------------------------------------------- #
def evaluate_sampled(scenario: str, base_inp: ScenarioInput, *,
                     occ_1st: float, total_om: float, fuel: float,
                     duration: int, wacc_real_target: float,
                     vintage_mult: float | None = None,
                     learning_rate_value: float | None = None) -> dict:
    """Return {'mode1':$/MWh, ...} phased prices for one sampled scenario.

    The non-sampled components (GCC, variable O&M) and the learning rate are
    treated exactly as in evaluate_deterministic (cost-vintage scaling unless a
    flat override is set; as-typed learning rate), so a draw whose sampled
    inputs equal scenario_values() reproduces the Deterministic row."""
    comp = components(scenario, base_inp)           # for gcc + (non-sampled) vom
    s = vintage_scale(base_inp, vintage_mult)
    ov = base_inp.overrides
    gcc = comp["gcc"] * (1.0 if ov.gcc[0] else s)
    vom = comp["vom"] * (1.0 if ov.vom[0] else s)
    fin = fin_for_target_wacc(base_inp.financial, wacc_real_target)
    inp = replace(base_inp, financial=fin, construction_duration_years=int(duration))
    with _learning_rate_override(learning_rate_value):
        modes, _ = _engine.evaluate_from_components(
            inp, occ_1st=occ_1st, gcc=gcc,
            est_total_om_mwh=total_om, vom_mwh=vom, fuel_mwh=fuel)
    return {m: getattr(modes, _PHASED_ATTR[m]) for m in MODES}


def scenario_values(scenario: str, inp: ScenarioInput, *,
                    vintage_mult: float | None = None,
                    occ_1st: float | None = None,
                    total_om_value: float | None = None) -> dict:
    """The scenario's own (deterministic) value of each UQ input.

    These are exactly the values evaluate_deterministic uses: the derived
    1st-unit OCC, total O&M and fuel (vintage-scaled unless a flat override is
    set, or the as-typed sheet value), the scenario's real WACC and its
    construction duration. In a one-variable UQ case the inputs that are not
    varied are held at these values, so that case is centred on the
    deterministic scenario rather than on the distribution anchors. Apply any
    as-typed real-WACC override to `inp.financial` first (fin_for_typed_real_wacc)."""
    s = vintage_scale(inp, vintage_mult)
    comp = components(scenario, inp)
    ov = inp.overrides
    occ = float(occ_1st) if occ_1st is not None else comp["occ_1st"] * (1.0 if ov.occ[0] else s)
    om = (float(total_om_value) if total_om_value is not None
          else comp["total_om"] * (1.0 if ov.fom[0] else s))
    fuel = comp["fuel"] * (1.0 if ov.fuel[0] else s)
    return {
        "occ": occ,
        "om": om,
        "fuel": fuel,
        "wacc": _finance.wacc(inp.financial)[2],
        "duration": inp.construction_duration_years,
    }


# Default BESS power sizing as a fraction of total installed NPP capacity
# (matches the uprate model and the sensitivity tool's convention).
BESS_POWER_FRAC = 0.20


def vintage_scale(inp: ScenarioInput, vintage_mult: float | None) -> float:
    """The factor by which a custom vintage rescales cost anchors relative to the
    engine's own dollar multiplier for this dollar year: vintage_mult / engine_mult.
    Returns 1.0 when no override (or the override equals the engine multiplier).

    The APEX engine multiplies BESS overnight CapEx by its own dollar multiplier
    (1.10 at USD2025), exactly as it does OCC/O&M/fuel. So to reach a CUSTOM vintage
    on the deterministic sheet (B59), the storage CapEx must be pre-scaled by this
    ratio before the engine applies its own multiplier -- matching how B59 scales
    the sheet's BESS adder."""
    engine_mult = _occ.dollar_multiplier(inp.dollar_year)
    if vintage_mult is None or abs(float(vintage_mult) - engine_mult) < 1e-12:
        return 1.0
    return float(vintage_mult) / engine_mult


def storage_inputs_enabled(mult: float = 1.0, power_frac: float = BESS_POWER_FRAC):
    """An enabled BESS StorageInputs with power+energy overnight CapEx scaled by
    `mult`. Shared by the UQ deterministic row and the sensitivity baseline so the
    BESS adder is identical across both (and equal to the deterministic sheet).

    NOTE: the engine applies its OWN dollar multiplier on top of `mult`; to reach a
    custom vintage, pass `mult = vintage_scale(inp, vintage_mult)` (see that helper)
    so the sheet's B59-scaled BESS adder is reproduced."""
    from apex.io.inputs import StorageInputs
    b = StorageInputs()
    return StorageInputs(
        enabled=True,
        bess_power_frac_of_peak=power_frac,
        bess_duration_hr=b.bess_duration_hr,
        energy_cost_per_kwh=b.energy_cost_per_kwh * float(mult),
        power_cost_per_kw=b.power_cost_per_kw * float(mult),
        # Grid connection is also vintage-scaled by the engine (storage.py), so it
        # must carry `mult` too for a custom vintage to match the sheet's BESS adder.
        grid_connection_cost_per_kwe=b.grid_connection_cost_per_kwe * float(mult),
        fom_fraction_of_overnight_capex=b.fom_fraction_of_overnight_capex,
        battery_life_years=b.battery_life_years,
        bess_itc_rate=b.bess_itc_rate,
        construction_years=b.construction_years,
        construction_spend_fractions=b.construction_spend_fractions,
    )


@contextmanager
def _learning_rate_override(value: float | None):
    """Temporarily force the engine's learning rate to `value` (a FRACTION) for the
    duration of the enclosed engine call, then restore it.

    AS-TYPED learning-rate override (the user's general rule). The engine always
    re-derives the learning rate from capacity -- ``scenarios/_engine.py`` calls
    ``occ_mod.learning_rate(tech.unit_capacity_mwe)`` where ``occ_mod`` IS the
    module ``apex.core.occ`` -- and ``evaluate_from_components`` exposes no
    learning-rate lever. Rather than edit ``src/apex`` (black box), we rebind the
    module attribute ``apex.core.occ.learning_rate`` to a constant-returning shim
    for the call and restore the original immediately after (finally). This changes
    no ``src/apex`` source; it only swaps a callable at runtime, like the flat/OCC
    overrides elsewhere in this module. When ``value`` is None this is a no-op, so
    non-override runs are byte-identical to before."""
    if value is None:
        yield
        return
    original = _occ.learning_rate
    lr = float(value)
    try:
        _occ.learning_rate = lambda *_a, **_k: lr   # noqa: E731 (scoped shim)
        yield
    finally:
        _occ.learning_rate = original


def evaluate_deterministic(scenario: str, inp: ScenarioInput,
                           vintage_mult: float | None = None,
                           occ_1st: float | None = None,
                           total_om_value: float | None = None,
                           wacc_real_value: float | None = None,
                           learning_rate_value: float | None = None) -> dict:
    """Phased prices for a plain deterministic APEX run (public API).

    When `vintage_mult` is None (or equals the engine's own vintage multiplier
    for this dollar year) and every as-typed override (`occ_1st`,
    `total_om_value`, `wacc_real_value`) is None, this is the plain engine run
    (exact). When a custom vintage multiplier is supplied (e.g. an overridden
    deterministic-sheet value the engine cannot represent), the vintage-dependent
    cost components are rescaled by vintage_mult / engine_mult and the price is
    rebuilt from components -- which reproduces compute_lcoe exactly at scale 1.0.

    AS-TYPED overrides (the user's general rule: a literal typed over a cell is
    used directly, its equation ignored):

    `occ_1st` is the LEARNING-PRESERVING first-unit OCC override (a direct B67
    edit): it replaces the engine's derived 1st-of-a-kind OCC but KEEPS the
    engine's multi-unit learning + phasing (overrides.occ stays off), matching the
    deterministic sheet. It is used AS ENTERED (the typed value already reflects
    the sheet's vintage), so it is NOT rescaled by the vintage factor.

    `total_om_value` is the AS-TYPED total O&M override (a direct B85 edit): it is
    used DIRECTLY as the engine's est_total_om_mwh, with variable O&M (B86) and
    fuel (B87) unchanged - exactly as the deterministic sheet shows. It is NOT
    decomposed into fixed B88 + variable B86 (that decomposition recomputes B88
    from the new B85 and does NOT reproduce the sheet's phased PPA), and it is used
    as entered (not vintage-rescaled, since the typed value already reflects the
    sheet's vintage).

    `wacc_real_value` is the AS-TYPED real operational WACC override (a direct B28
    edit): the cell's formula is ignored and the real WACC is forced to the typed
    value everywhere, by back-solving the cost of equity (holding debt/tax/
    inflation/premium and the debt/equity split fixed) via fin_for_target_wacc.

    This keeps the 'Deterministic <- plain APEX run' row equal to the
    deterministic sheet even when the vintage, the 1st-unit OCC, the total O&M
    and/or the real WACC is overridden."""
    engine_mult = _occ.dollar_multiplier(inp.dollar_year)
    vintage_custom = (vintage_mult is not None
                      and abs(float(vintage_mult) - engine_mult) >= 1e-12)
    # A real-WACC as-typed override (direct B28 edit) forces the real WACC to the
    # typed value the way the sheet does: nominal operational/construction WACC (and
    # hence CFF/PVD/TCI) are held at their original values, only the real rate moves.
    if wacc_real_value is not None:
        inp = replace(inp, financial=fin_for_typed_real_wacc(inp.financial,
                                                             float(wacc_real_value)))
    no_astyped = (occ_1st is None and total_om_value is None)
    if not vintage_custom and no_astyped and wacc_real_value is None \
            and learning_rate_value is None:
        modes = apex.compute_lcoe(inp, scenario)
        return {m: getattr(modes, _PHASED_ATTR[m]) for m in MODES}
    s = (float(vintage_mult) / engine_mult) if vintage_custom else 1.0
    comp = components(scenario, inp)
    # A FLAT override (EXT_OCC_VALUE / EXT_FUEL via ExternalOverrides) is applied
    # as entered and is NOT scaled by the cost-vintage factor - it mirrors the
    # sheet formula =IF(EXT_*_ENABLED="Yes", EXT_*_VALUE, <equation>*vintage), where
    # only the equation branch carries the vintage. components() already returns the
    # flat (vintage-independent) value for an enabled override, so those components
    # must NOT be multiplied by s again. Equation-derived components still scale.
    ov = inp.overrides
    occ_s = 1.0 if ov.occ[0] else s
    fuel_s = 1.0 if ov.fuel[0] else s
    vom_s = 1.0 if ov.vom[0] else s
    gcc_s = 1.0 if ov.gcc[0] else s
    # total_om already reflects a flat fixed-O&M override (the engine folds the
    # overridden $/kW-yr fom back into the $/MWh total in components()), so when fom
    # is overridden the total must not be re-scaled by the vintage factor.
    totom_s = 1.0 if ov.fom[0] else s
    # occ_1st override (direct B67 edit) replaces the derived 1st-unit OCC and is
    # used AS ENTERED (already vintage-reflected), so it is NOT scaled by s. Learning
    # stays ON because overrides.occ is off (occ_1st is carried separately, never put
    # into ExternalOverrides). Falls back to the derived (optionally vintage-scaled)
    # 1st-unit OCC when no occ_1st override is given.
    occ_1st_eff = float(occ_1st) if occ_1st is not None else comp["occ_1st"] * occ_s
    # total_om_value (direct B85 edit) is used AS TYPED as the engine's total O&M,
    # overriding both the derived total and any flat fom/vom decomposition. The typed
    # value already reflects the sheet's vintage, so it is NOT rescaled by s.
    totom_eff = (float(total_om_value) if total_om_value is not None
                 else comp["total_om"] * totom_s)
    # AS-TYPED learning-rate override: force the engine's learning rate to the typed
    # value (a fraction) for this call only. No-op when learning_rate_value is None.
    with _learning_rate_override(learning_rate_value):
        modes, _ = _engine.evaluate_from_components(
            inp,
            occ_1st=occ_1st_eff,
            gcc=comp["gcc"] * gcc_s,
            est_total_om_mwh=totom_eff,
            vom_mwh=comp["vom"] * vom_s,
            fuel_mwh=comp["fuel"] * fuel_s)
    return {m: getattr(modes, _PHASED_ATTR[m]) for m in MODES}


# --------------------------------------------------------------------------- #
#  Distribution samplers (numpy only - no scipy dependency)
# --------------------------------------------------------------------------- #
# z-scores for the percentile the "Conservative" anchor represents.
Z_FOR_PERCENTILE = {"P75": 0.674490, "P80": 0.841621, "P85": 1.036433, "P90": 1.281552}


def sample_lognormal(median: float, upper: float, z_p: float, n: int,
                     rng: np.random.Generator) -> np.ndarray:
    """Lognormal with ln(median)=mu (P50) and sigma=ln(upper/median)/z_p."""
    mu = np.log(median)
    sigma = max(np.log(upper / median) / z_p, 1e-9)
    return np.exp(rng.normal(mu, sigma, n))


def sample_pert(a: float, m: float, b: float, lam: float, n: int,
                rng: np.random.Generator) -> np.ndarray:
    """Beta-PERT on [a, b] with mode m. lam=4 is the standard PERT; a smaller
    lam (e.g. 2) widens it ('broader PERT'). If the anchors are degenerate
    (a==b) returns a constant."""
    lo, hi = min(a, b), max(a, b)
    if hi - lo < 1e-12:
        return np.full(n, m)
    m = min(max(m, lo), hi)
    alpha = 1.0 + lam * (m - lo) / (hi - lo)
    beta = 1.0 + lam * (hi - m) / (hi - lo)
    return lo + rng.beta(alpha, beta, n) * (hi - lo)


def sample_discrete(pmf: dict, n: int, rng: np.random.Generator) -> np.ndarray:
    """Sample integer values from a {value: probability} mapping."""
    values = np.array(sorted(pmf), dtype=float)
    probs = np.array([pmf[v] for v in sorted(pmf)], dtype=float)
    probs = probs / probs.sum()
    return rng.choice(values, size=n, p=probs)


def sample_triangular(a: float, m: float, b: float, n: int,
                      rng: np.random.Generator) -> np.ndarray:
    """Triangular distribution on [a, b] with mode m (a<=m<=b)."""
    lo, hi = min(a, b), max(a, b)
    if hi - lo < 1e-12:
        return np.full(n, m)
    m = min(max(m, lo), hi)
    return rng.triangular(lo, m, hi, n)


def sample_uniform(a: float, b: float, n: int,
                   rng: np.random.Generator) -> np.ndarray:
    """Uniform distribution on [a, b] (mode ignored)."""
    lo, hi = min(a, b), max(a, b)
    if hi - lo < 1e-12:
        return np.full(n, lo)
    return rng.uniform(lo, hi, n)


# PERT peakedness constants: 4 = standard PERT, 2 = broader (more spread).
PERT_LAMBDA_STANDARD = 4.0
PERT_LAMBDA_BROADER = 2.0

# The distribution names offered in the interactive workbook dropdowns, and
# which inputs offer which (first entry = default).
DIST_CHOICES = {
    "occ":      ["Lognormal", "Triangular", "Standard PERT", "Broader PERT", "Uniform"],
    "om":       ["Lognormal", "Triangular", "Standard PERT", "Broader PERT", "Uniform"],
    "fuel":     ["Standard PERT", "Broader PERT", "Triangular", "Uniform"],
    "wacc":     ["Standard PERT", "Broader PERT", "Triangular", "Uniform"],
    "duration": ["Discrete"],
}


def is_lognormal(dist: str) -> bool:
    """True when the distribution name is Lognormal (2-parameter)."""
    return dist.strip().lower() == "lognormal"


def write_anchor_row(ws, f, row, label, dist, anchors, *, num_fmt="num"):
    """Write one shape-aware anchor row on an 'Inputs (as used)' sheet.

    Lognormal is a 2-parameter shape: show only Moderate (= median) and
    Conservative (= upper), leaving the Advanced/Min column blank. Every other
    shape is 3-point: show Advanced, Moderate, Conservative. The chosen
    distribution name is written in the last column.

    ws/f     : worksheet + the format dict (needs 'cell' and num_fmt keys).
    anchors  : (advanced, moderate, conservative) tuple.
    num_fmt  : format key to use for the numeric cells ('num' or 'num3').
    Returns the next free row (row + 1)."""
    a_, m_, b_ = anchors
    ws.write(row, 0, label, f["cell"])
    # Each anchor slot that the chosen shape does not use arrives as None:
    #   Lognormal -> advanced is None   Uniform -> moderate is None
    def _w(col, val):
        if val is None:
            ws.write_blank(row, col, None, f["cell"])
        else:
            ws.write(row, col, val, f[num_fmt])
    _w(1, a_); _w(2, m_); _w(3, b_)
    ws.write(row, 4, dist, f["cell"])
    return row + 1


def sample_lognormal_mu_sigma(mu: float, sigma: float, n: int,
                              rng: np.random.Generator) -> np.ndarray:
    """Lognormal drawn from explicit log-space parameters mu and sigma."""
    return np.exp(rng.normal(mu, max(float(sigma), 1e-9), n))


def lognormal_mu_sigma(median: float, upper: float, z_p: float) -> tuple[float, float]:
    """The (mu, sigma) a Lognormal uses given the median (P50) and the upper
    (Conservative) anchor at percentile z_p: mu=ln(median), sigma=ln(upper/median)/z_p."""
    mu = float(np.log(median))
    sigma = float(max(np.log(upper / median) / z_p, 1e-9))
    return mu, sigma


def sample_by_dist(dist: str, lo: float, mode: float, hi: float, n: int,
                   rng: np.random.Generator, *, z_p: float = 1.281552,
                   mu: float | None = None, sigma: float | None = None) -> np.ndarray:
    """Draw n samples given a distribution NAME and three anchor points.

    dist : one of the names in DIST_CHOICES (case-insensitive).
    lo/mode/hi : Advanced/Min, Moderate/Mode (= P50 for Lognormal), Conservative/Max.
    z_p : z-score for the 'Conservative' percentile (Lognormal only).
    mu/sigma : optional explicit log-space Lognormal parameters. When BOTH are
        given they OVERRIDE the anchor-derived mu/sigma (advanced use only);
        ignored for every non-Lognormal distribution.

    For Lognormal the median = `mode` and the upper (Conservative) anchor = `hi`,
    matching the original behaviour; lo is ignored for Lognormal.
    """
    d = dist.strip().lower()
    if d == "lognormal":
        if mu is not None and sigma is not None:
            return sample_lognormal_mu_sigma(mu, sigma, n, rng)
        return sample_lognormal(mode, hi, z_p, n, rng)
    if d == "triangular":
        return sample_triangular(lo, mode, hi, n, rng)
    if d in ("standard pert", "pert"):
        return sample_pert(lo, mode, hi, PERT_LAMBDA_STANDARD, n, rng)
    if d == "broader pert":
        return sample_pert(lo, mode, hi, PERT_LAMBDA_BROADER, n, rng)
    if d == "uniform":
        return sample_uniform(lo, hi, n, rng)
    raise ValueError("unknown distribution %r (choices: %s)"
                     % (dist, ", ".join(sorted(set(sum(DIST_CHOICES.values(), []))))))


def dist_params(dist: str, lo: float, mode: float, hi: float, *,
                z_p: float = 1.281552, mu: float | None = None,
                sigma: float | None = None, pmf: dict | None = None) -> dict:
    """Return a distribution's native parameters plus implied mean/SD/min/max.

    The returned dict always has 'mean', 'sd', 'min', 'max' and a 'native' list
    of (name, value) pairs describing the shape's own parameters. Values are
    analytic (closed-form), not sampled."""
    d = dist.strip().lower()
    if d == "discrete" or pmf is not None:
        vals = np.array(sorted(pmf), dtype=float)
        p = np.array([pmf[v] for v in sorted(pmf)], dtype=float)
        p = p / p.sum()
        mean = float((vals * p).sum())
        sd = float(np.sqrt(((vals - mean) ** 2 * p).sum()))
        return {"mean": mean, "sd": sd, "min": float(vals.min()),
                "max": float(vals.max()),
                "native": [("P(%g yr)" % v, float(pp)) for v, pp in zip(vals, p)]}
    # The anchor slot a shape does not use may arrive as None (Lognormal ->
    # advanced None; Uniform -> moderate None). Only compute lo_/hi_ from the
    # slots the shape actually reads.
    if d == "lognormal":
        if mu is None or sigma is None:
            mu, sigma = lognormal_mu_sigma(mode, hi, z_p)
        mean = float(np.exp(mu + sigma ** 2 / 2.0))
        sd = float(np.sqrt((np.exp(sigma ** 2) - 1.0) * np.exp(2 * mu + sigma ** 2)))
        median = float(np.exp(mu))
        # lognormal is unbounded; report practical 1st/99th percentiles as min/max
        p01 = float(np.exp(mu - 2.326348 * sigma))
        p99 = float(np.exp(mu + 2.326348 * sigma))
        return {"mean": mean, "sd": sd, "min": p01, "max": p99,
                "native": [("mu (log)", mu), ("sigma (log)", sigma),
                           ("median", median)]}
    # Non-lognormal shapes read lo (advanced) and hi (conservative); PERT/Tri
    # also read mode. Uniform's mode arrives as None and is not referenced.
    lo_, hi_ = (min(lo, hi), max(lo, hi))
    if d == "triangular":
        a, m, b = lo_, min(max(mode, lo_), hi_), hi_
        mean = (a + m + b) / 3.0
        var = (a*a + m*m + b*b - a*m - a*b - m*b) / 18.0
        return {"mean": mean, "sd": float(np.sqrt(max(var, 0.0))),
                "min": a, "max": b,
                "native": [("a (min)", a), ("mode", m), ("b (max)", b)]}
    if d in ("standard pert", "pert", "broader pert"):
        lam = PERT_LAMBDA_BROADER if d == "broader pert" else PERT_LAMBDA_STANDARD
        a, m, b = lo_, min(max(mode, lo_), hi_), hi_
        if b - a < 1e-12:
            return {"mean": m, "sd": 0.0, "min": a, "max": b,
                    "native": [("lambda", lam), ("alpha", float("nan")),
                               ("beta", float("nan"))]}
        alpha = 1.0 + lam * (m - a) / (b - a)
        beta = 1.0 + lam * (b - m) / (b - a)
        mean = a + (b - a) * alpha / (alpha + beta)
        var = (b - a) ** 2 * (alpha * beta) / ((alpha + beta) ** 2 * (alpha + beta + 1.0))
        return {"mean": float(mean), "sd": float(np.sqrt(max(var, 0.0))),
                "min": a, "max": b,
                "native": [("lambda", lam), ("alpha", float(alpha)),
                           ("beta", float(beta)), ("mode", m)]}
    if d == "uniform":
        a, b = lo_, hi_
        return {"mean": (a + b) / 2.0, "sd": float((b - a) / np.sqrt(12.0)),
                "min": a, "max": b, "native": [("a (min)", a), ("b (max)", b)]}
    raise ValueError("unknown distribution %r" % dist)


# --------------------------------------------------------------------------- #
#  Rank-correlation induction (Gaussian-copula / Iman-Conover style).
#  Marginals are preserved EXACTLY; a target rank-correlation structure is
#  imposed directly, so every drawn scenario is valid (no rejection sampling).
# --------------------------------------------------------------------------- #
def induce_rank_correlation(cols: dict[str, np.ndarray], corr: dict,
                            rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Reorder each column so the set has the requested Spearman-style rank
    correlations, keeping every column's marginal distribution unchanged.

    cols : {name: 1-D array of length n}
    corr : {(name_a, name_b): rho}  (symmetric; missing pairs => 0)
    """
    names = list(cols)
    k = len(names)
    n = len(next(iter(cols.values())))
    # Build the target correlation matrix.
    C = np.eye(k)
    idx = {nm: i for i, nm in enumerate(names)}
    for (a, b), rho in corr.items():
        if a in idx and b in idx and rho:
            C[idx[a], idx[b]] = C[idx[b], idx[a]] = float(rho)
    if np.allclose(C, np.eye(k)):
        return {nm: np.array(cols[nm]) for nm in names}       # independent

    # Nearest-PSD fix if the user-entered matrix is not positive definite.
    try:
        L = np.linalg.cholesky(C)
    except np.linalg.LinAlgError:
        w, V = np.linalg.eigh(C)
        w = np.clip(w, 1e-8, None)
        C = V @ np.diag(w) @ V.T
        d = np.sqrt(np.diag(C))
        C = C / np.outer(d, d)
        L = np.linalg.cholesky(C)

    # Correlated Gaussian reference, then rank-match each marginal onto it.
    Z = rng.standard_normal((n, k)) @ L.T
    out = {}
    for j, nm in enumerate(names):
        order_of_ref = np.argsort(np.argsort(Z[:, j]))   # ranks of reference
        srt = np.sort(cols[nm])                          # sorted marginal
        out[nm] = srt[order_of_ref]
    return out


# --------------------------------------------------------------------------- #
#  Capacity-factor helper for the sensitivity sweep
# --------------------------------------------------------------------------- #
def tech_for_target_cf(tech: TechnicalInputs, target_cf: float) -> TechnicalInputs:
    """Return technical inputs whose FINAL capacity factor equals `target_cf`.

    The engine's capacity factor is cycle/(cycle+outage) - unplanned_outage_frac,
    and those three fields are used nowhere else in the pricing engine.

    * target <= refuelling-limited CF: set the unplanned-outage fraction to the gap.
    * target >  refuelling-limited CF: the old trick (a NEGATIVE unplanned fraction)
      is rejected by the input validation on main, so instead set the unplanned
      fraction to 0 and shorten the refuelling outage so that
      cycle/(cycle+outage) == target. The resulting capacity factor, and hence
      every price, is identical.
    """
    cycle = tech.refuel_cycle_months
    cycle_cf = cycle / (cycle + tech.refuel_outage_months)
    if target_cf <= cycle_cf:
        return replace(tech, unplanned_outage_frac=cycle_cf - target_cf)
    if not 0 < target_cf <= 1:
        raise ValueError(f"target capacity factor must be in (0, 1], got {target_cf}")
    return replace(tech, unplanned_outage_frac=0.0,
                   refuel_outage_months=cycle * (1.0 / target_cf - 1.0))


def summary_stats(samples: np.ndarray, target: float) -> dict:
    """P10/P50/Mean/P90/Std/min/max and P(price > target) for a sample array."""
    return {
        "P10": float(np.percentile(samples, 10)),
        "P50": float(np.percentile(samples, 50)),
        "Mean": float(np.mean(samples)),
        "P90": float(np.percentile(samples, 90)),
        "Std": float(np.std(samples, ddof=1)),
        "Min": float(np.min(samples)),
        "Max": float(np.max(samples)),
        "P_gt_target": float(np.mean(samples > target)),
    }



def write_mode_charts(wb, ws, data_ws, data_name, title, res, cases, start_row):
    """For EVERY pricing mode write: one P10-P50-P90 summary chart (across cases)
    plus one histogram per case. Chart source data goes on data_ws.
    Returns the next free row on ws."""
    n_cases = len(cases)
    hdr_fmt = wb.add_format({"bold": True, "font_size": 13, "font_color": "#1F3864"})
    row = start_row

    for mi, mode in enumerate(MODES):
        label = MODE_LABELS[mode]
        ws.write(row, 0, f"{label} - distribution charts", hdr_fmt)
        row += 1

        # Data-sheet layout: each mode gets its own row band / column band
        sum_row0 = mi * (n_cases + 2)
        hist_col0 = 6 + mi * n_cases * 3

        # Summary table for this mode
        data_ws.write(sum_row0, 0, f"Case ({label})")
        data_ws.write_row(sum_row0, 1, ["p10", "p50-p10", "p90-p50", "Mean"])
        for i, case in enumerate(cases):
            s = res["case_stats"][case][mode]
            r_ = sum_row0 + 1 + i
            data_ws.write(r_, 0, case)
            data_ws.write(r_, 1, round(s["P10"], 2))
            data_ws.write(r_, 2, round(s["P50"] - s["P10"], 2))
            data_ws.write(r_, 3, round(s["P90"] - s["P50"], 2))
            data_ws.write(r_, 4, round(s["Mean"], 2))
        first, last = sum_row0 + 1, sum_row0 + n_cases

        # Stacked column chart (series 0 is an invisible offset)
        box = wb.add_chart({"type": "column", "subtype": "stacked"})
        box.add_series({"name": "P10 (base)",
                        "categories": [data_name, first, 0, last, 0],
                        "values": [data_name, first, 1, last, 1],
                        "fill": {"none": True}})
        box.add_series({"name": "P10-P50",
                        "categories": [data_name, first, 0, last, 0],
                        "values": [data_name, first, 2, last, 2],
                        "fill": {"color": "#8FAADC"}})
        box.add_series({"name": "P50-P90",
                        "categories": [data_name, first, 0, last, 0],
                        "values": [data_name, first, 3, last, 3],
                        "fill": {"color": "#2E5597"}})
        box.set_title({"name": f"{title}: {label} P10-P50-P90 by case"})
        box.set_y_axis({"name": "$/MWh", "num_format": "0.00"})
        box.set_size({"width": 620, "height": 320})
        box.set_legend({"position": "bottom", "delete_series": [0]})
        ws.insert_chart(row, 0, box)
        row += 17

        # One histogram per case, two per row
        for ci, case in enumerate(cases):
            arr = res["cases"][case][mode]
            counts, edges = np.histogram(arr, bins=25)
            centers = (edges[:-1] + edges[1:]) / 2.0
            col = hist_col0 + ci * 3
            data_ws.write(0, col, f"{case} {mode} center")
            data_ws.write(0, col + 1, "count")
            for k in range(len(counts)):
                data_ws.write(k + 1, col, round(float(centers[k]), 2))
                data_ws.write(k + 1, col + 1, int(counts[k]))

            hist = wb.add_chart({"type": "column"})
            hist.add_series({
                "name": case,
                "categories": [data_name, 1, col, len(counts), col],
                "values": [data_name, 1, col + 1, len(counts), col + 1],
                "fill": {"color": "#C55A11" if case == "Accumulated" else "#2E5597"},
                "gap": 0})
            hist.set_title({"name": f"{title}: {case} ({label})"})
            hist.set_x_axis({"name": "$/MWh", "num_format": "0.00"})
            hist.set_y_axis({"name": "count"})
            hist.set_legend({"none": True})
            hist.set_size({"width": 440, "height": 250})
            ws.insert_chart(row + (ci // 2) * 14, 0, hist,
                            {"x_offset": (ci % 2) * 460})
        row += ((n_cases + 1) // 2) * 14 + 2

    return row

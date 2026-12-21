"""APEX Uncertainty Quantification (Monte Carlo).

WHAT IT DOES
    Treats the deterministic APEX engine as a black box and propagates the
    uncertainty in five uncertain inputs through it, producing a distribution of
    each of the four PPA/LCOE prices for the Greenfield and C2N scenarios.

    Sampled inputs and their distributions (per the step-by-step UQ spec):
        * First-unit (BOAK) OCC .......... Lognormal  (median = Moderate anchor)
        * Total O&M ($/MWh) .............. Lognormal  (median = Moderate anchor)
        * Fuel ($/MWh) ................... Beta-PERT  (Advanced / Moderate / Cons.)
        * Real WACC ...................... Beta-PERT  (editable min / mode / max)
        * Construction duration (years) .. Discrete   (editable PMF)

    The sampled BOAK OCC / total O&M / fuel are injected BEFORE APEX's own
    multipliers, so learning curve, multi-unit bulk saving, construction-finance
    factor, phasing and residual value are all applied by APEX exactly as in a
    deterministic run (we never sample the final TCI directly). Variable O&M is
    NOT sampled: APEX derives fixed O&M = (total O&M - VOM); sampling both would
    double-count. The learning rate is read from APEX, never sampled.

    Rank correlations between OCC, construction duration and WACC are imposed
    directly (Gaussian-copula / Iman-Conover), so every draw is valid - there is
    no rejection sampling and you get exactly N scenarios.

HOW TO RUN
    apex uq --scenarios greenfield --n 10000 --out uq.xlsx
    apex uq --input my_scenario.json --scenarios greenfield --json-out uq.json
    python -m apex.analysis.uq ...          (same options)
    From Python: apex.analysis.run_uq(inp, "greenfield", n=10000)

    Options (run with --help for the full list):
        --input <file.json> scenario to start from (default: scenario defaults)
        --n 10000           number of Monte Carlo scenarios (default 10000)
        --seed 12345        RNG seed for reproducibility
        --storage           include the battery adder if the scenario has none
        --out <path.xlsx>   results workbook (default APEX_UQ_results.xlsx)
        --json-out <file>   also write a JSON summary of the results

WHERE THE RESULTS ARE
    One Excel workbook with, per scenario, an "Inputs" sheet (the assumptions
    used) and a "Results" sheet (P10/P50/Mean/P90/Std, P(price > target), and
    distribution charts), plus the optional JSON summary.

NOTE
    Many flags mirror cells of the APEX Excel dashboard kept in the GitLab APEX
    repository (cell names such as B67 in the help text refer to it). They are
    ordinary inputs here; a JSON scenario covers most of them.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import replace

import numpy as np
import xlsxwriter

from apex.analysis import common as ac


# ======================================================================= #
#  CONFIG  -- edit these, then re-run.
# ======================================================================= #
N_ITER_DEFAULT = 10_000
SEED_DEFAULT = 12345

# Which upper percentile the "Conservative" anchor represents (sets lognormal
# spread). One of "P75", "P80", "P85", "P90". Only used for Lognormal inputs.
CONSERVATIVE_PERCENTILE = "P90"

# Per-input distribution choice (first entry of ac.DIST_CHOICES[...] = default).
# OCC/O&M default Lognormal; fuel/WACC default Standard PERT; duration Discrete.
DIST = {
    "occ": "Lognormal",
    "om": "Lognormal",
    "fuel": "Standard PERT",
    "wacc": "Standard PERT",
    "duration": "Discrete",
}

# Report P(price > TARGET_PRICE) for every mode, $/MWh.
TARGET_PRICE = 100.0



# Optional overrides of the three anchors (Advanced/Moderate/Conservative) per
# input. None = use the default (PDF for OCC/O&M, APEX for fuel, WACC-min/max for
# wacc). Keys "occ","om","fuel"; each maps to a dict with any of "a","m","b".
# These are driven from the interactive workbook's editable anchor cells.
ANCHOR_OVERRIDES: dict[str, dict[str, float]] = {}

# Optional explicit Lognormal log-space parameters (advanced; override the
# anchor-derived mu/sigma). Only applied when BOTH mu and sigma are given for an
# input, and only if that input's distribution is Lognormal. Keys "occ","om".
LOGNORMAL_OVERRIDES: dict[str, dict[str, float]] = {}

# Optional override of the construction-duration discrete PMF, as {year: prob}.
# When non-empty it REPLACES the scenario default DURATION_PMF for this run; the
# probabilities must sum to 1 (validated in main()). Driven from the editable
# year/probability table in the interactive workbook.
PMF_OVERRIDE: dict[int, float] = {}

# Optional cost-vintage multiplier override (deterministic-sheet B59). None = auto
# (resolved from the dollar-year selection). When set, every vintage-dependent cost
# anchor AND the deterministic row rescale to this multiplier so an override on the
# deterministic sheet propagates into the UQ results.
VINTAGE_MULT_OVERRIDE: float | None = None

# Storage (BESS) follows the scenario: OFF by default, like the engine and the
# workbook (BESS_ENABLED = "No"). --storage turns it on (the dashboard passes it
# when the deterministic sheet has BESS_ENABLED = "Yes"). When on, the storage
# adder is part of the scenario: it is included in the Deterministic row and in
# every sampled case (BESS itself is not an uncertain input).
STORAGE_ENABLED: bool = False
STORAGE_FORCE_OFF: bool = False   # --no-storage: off even if the scenario has it on

# Turn the input correlations on/off, and the correlation values themselves.
# Only the three pairs among SAMPLED inputs are used. (Learning rate is NOT
# sampled, so there is deliberately no OCC-learning-rate correlation.)
CORRELATIONS_ON = True
CORRELATIONS = {
    ("occ", "duration"): 0.5,
    ("duration", "wacc"): 0.3,
    ("occ", "wacc"): 0.4,
}

# The individual-input cases (each varies ONE input, others held at baseline)
# plus the accumulated case (all vary together, with correlations).
UQ_CASES = ["OCC", "O&M", "Fuel", "Duration", "WACC", "Accumulated"]
CASE_INPUT = {"OCC": "occ", "O&M": "om", "Fuel": "fuel",
              "Duration": "duration", "WACC": "wacc"}


def _canonical_dist(input_key: str, name: str) -> str:
    """Map a (possibly lower/variant) distribution name to the canonical label
    offered for this input; raise if it is not a valid choice."""
    for choice in ac.DIST_CHOICES[input_key]:
        if choice.lower() == name.strip().lower():
            return choice
    raise SystemExit("Invalid distribution %r for %s. Choices: %s"
                     % (name, input_key, ", ".join(ac.DIST_CHOICES[input_key])))

# Discrete construction-duration PMF per scenario (years must be in 1..10 so
# APEX has a construction-finance weight table for them). Illustrative; edit.
DURATION_PMF = {
    "greenfield": {5: 0.05, 6: 0.20, 7: 0.35, 8: 0.22, 9: 0.12, 10: 0.06},
    "c2n":        {3: 0.15, 4: 0.35, 5: 0.30, 6: 0.20},
}

# Which scenarios run is controlled by --scenarios (default: all of
# BASELINE_CONFIG); the numeric engine exists only for greenfield & c2n.
SCENARIO_TITLE = {"greenfield": "Greenfield", "c2n": "C2N", "uprate": "Uprate"}


# ======================================================================= #
#  Monte Carlo
# ======================================================================= #
def _apply_anchor_overrides(anchors: dict) -> dict:
    """Return anchors with any ANCHOR_OVERRIDES applied (a/m/b per input).

    None slots (unused by the chosen shape) are preserved unless the override
    explicitly supplies that slot."""
    out = dict(anchors)
    for key in ("occ", "om", "fuel", "wacc"):
        ov = ANCHOR_OVERRIDES.get(key)
        if not ov:
            continue
        a, m, b = out[key]
        out[key] = (
            float(ov["a"]) if ov.get("a") is not None else a,
            float(ov["m"]) if ov.get("m") is not None else m,
            float(ov["b"]) if ov.get("b") is not None else b,
        )
    return out


def _lognormal_override(key: str):
    """Return (mu, sigma) if both are set for this input, else (None, None)."""
    ov = LOGNORMAL_OVERRIDES.get(key)
    if ov and ov.get("mu") is not None and ov.get("sigma") is not None:
        return float(ov["mu"]), float(ov["sigma"])
    return None, None


def _draw_marginals(scenario, base, anchors, n, rng):
    """Draw each input's marginal once, honouring its chosen distribution.

    WACC IS an uncertain input in the UQ: it is sampled from its chosen shape
    using the WACC anchors (3.50 / 5.50 / 8.50 %). The deterministic WACC is NOT
    used here; it is used (held fixed) in the sensitivity analysis."""
    z_p = ac.Z_FOR_PERCENTILE[CONSERVATIVE_PERCENTILE]
    occ_a, occ_m, occ_b = anchors["occ"]
    om_a, om_m, om_b = anchors["om"]
    fuel_a, fuel_m, fuel_b = anchors["fuel"]
    wacc_a, wacc_m, wacc_b = anchors["wacc"]
    occ_mu, occ_sig = _lognormal_override("occ")
    om_mu, om_sig = _lognormal_override("om")
    return {
        "occ": ac.sample_by_dist(DIST["occ"], occ_a, occ_m, occ_b, n, rng, z_p=z_p,
                                 mu=occ_mu, sigma=occ_sig),
        "om": ac.sample_by_dist(DIST["om"], om_a, om_m, om_b, n, rng, z_p=z_p,
                                mu=om_mu, sigma=om_sig),
        "fuel": ac.sample_by_dist(DIST["fuel"], fuel_a, fuel_m, fuel_b, n, rng, z_p=z_p),
        "wacc": ac.sample_by_dist(DIST["wacc"], wacc_a, wacc_m, wacc_b, n, rng, z_p=z_p),
        "duration": ac.sample_discrete(anchors["pmf"], n, rng),
    }


def _evaluate_columns(scenario, base, cols, n, vintage_mult=None, learning_rate_value=None):
    """Push n scenarios (given per-input columns) through APEX; return prices."""
    prices = {m: np.empty(n) for m in ac.MODES}
    occ_a, om_a, fuel_a, wacc_a, dur_a = (cols["occ"], cols["om"], cols["fuel"],
                                          cols["wacc"], cols["duration"])
    for i in range(n):
        res = ac.evaluate_sampled(
            scenario, base,
            occ_1st=float(occ_a[i]), total_om=float(om_a[i]), fuel=float(fuel_a[i]),
            duration=int(round(float(dur_a[i]))), wacc_real_target=float(wacc_a[i]),
            vintage_mult=vintage_mult, learning_rate_value=learning_rate_value)
        for m in ac.MODES:
            prices[m][i] = res[m]
    return prices


def run_scenario(scenario: str, n: int, rng: np.random.Generator,
                 overrides: dict | None = None,
                 base_input=None) -> dict:
    """Run the Monte Carlo for one scenario, producing SIX cases:
    OCC-only, O&M-only, Fuel-only, Duration-only, WACC-only (each varies one
    input, others held at baseline), and Accumulated (all vary, correlated).

    `base_input` is an optional starting ScenarioInput (e.g. from a JSON file);
    the scenario defaults are used otherwise."""
    base = ac.baseline(scenario, overrides, base=base_input)

    # Cost-vintage multiplier: an override on the deterministic sheet (B59) must
    # propagate into every vintage-dependent anchor and the deterministic row.
    vm = ac.resolve_vintage_mult(base.dollar_year, VINTAGE_MULT_OVERRIDE)

    # Learning-preserving 1st-unit OCC override (direct B67 edit): it feeds ONLY the
    # deterministic reference row (so that row matches the sheet's phased PPA), and
    # must NOT touch the OCC uncertainty sampling/anchors (UQ owns the OCC spread).
    occ_1st_ovr = (overrides or {}).get("occ_1st")
    if occ_1st_ovr is not None:
        occ_1st_ovr = float(occ_1st_ovr)

    # AS-TYPED overrides of normally-formula cells (B85 Total O&M, B28 real WACC):
    # they feed ONLY the deterministic reference row so it matches the sheet's phased
    # PPA. They do NOT touch the O&M / WACC uncertainty sampling (UQ owns those
    # spreads: O&M is sampled from its anchors, WACC from its 3.50/5.50/8.50 anchors).
    total_om_ovr = (overrides or {}).get("total_om_value")
    if total_om_ovr is not None:
        total_om_ovr = float(total_om_ovr)
    wacc_real_ovr = (overrides or {}).get("wacc_real_value")
    if wacc_real_ovr is not None:
        wacc_real_ovr = float(wacc_real_ovr)
    # AS-TYPED learning-rate override (direct edit of the Learning Rate cell): feeds
    # ONLY the deterministic reference row, exactly like the other as-typed overrides.
    # UQ does NOT sample the learning rate (it is read from APEX), so sampling is
    # untouched.
    learning_rate_ovr = (overrides or {}).get("learning_rate_value")
    if learning_rate_ovr is not None:
        learning_rate_ovr = float(learning_rate_ovr)

    # Distribution-type-dependent anchors: Lognormal uses the capacity-scaled
    # values (x vintage); PERT/Broader/Triangular use the fixed three-point
    # reference values (rescaled by vintage); Uniform uses advanced + conservative.
    # WACC IS an uncertain input in the UQ, sampled from its fixed anchors
    # (3.50/5.50/8.50 %); the deterministic WACC is NOT used here (it is used,
    # held fixed, in the sensitivity analysis instead).
    anchors = {
    "occ":  ac.occ_anchors3(base, DIST["occ"], scenario=scenario, vintage_mult=vm),
    "om":   ac.om_total_anchors3(base, DIST["om"], scenario=scenario, vintage_mult=vm),
    "fuel": ac.fuel_anchors3(base, DIST["fuel"], scenario=scenario, vintage_mult=vm),
    "wacc": ac.wacc_anchors3(DIST["wacc"]),
    "pmf": dict(PMF_OVERRIDE) if PMF_OVERRIDE else DURATION_PMF[scenario],
     }

    anchors = _apply_anchor_overrides(anchors)

    # Storage and an as-typed real WACC are part of the deterministic scenario, so
    # they apply to the sampled cases as well as to the Deterministic row (storage
    # CapEx pre-scaled by the vintage ratio so the engine's own dollar multiplier
    # lands it on the overridden vintage, matching how B59 scales the sheet).
    # Storage follows the scenario (a JSON "storage" section is used as given);
    # --storage switches it on with the default battery if the scenario has none,
    # and --no-storage switches it off.
    if STORAGE_FORCE_OFF:
        base = replace(base, storage=replace(base.storage, enabled=False))
    elif STORAGE_ENABLED and not base.storage.enabled:
        base = replace(base, storage=ac.storage_inputs_enabled(ac.vintage_scale(base, vm)))
    if wacc_real_ovr is not None:
        base = replace(base, financial=ac.fin_for_typed_real_wacc(base.financial, wacc_real_ovr))

    # In the one-variable cases the inputs that are NOT varied are held at the
    # scenario's own values (those of the Deterministic row), not at the centres of
    # their distributions, so each case is centred on the deterministic scenario.
    base_vals = ac.scenario_values(scenario, base, vintage_mult=vm,
                                   occ_1st=occ_1st_ovr, total_om_value=total_om_ovr)
    lr = ac.learning_rate(scenario, base)

    # Draw each marginal once; reuse the same draws so the individual cases are
    # consistent slices of the same sampling.
    marg = _draw_marginals(scenario, base, anchors, n, rng)

    cases = {}          # case name -> {mode: price array}
    case_stats = {}     # case name -> {mode: stats dict}

    # ---- 5 individual cases: vary one input, hold the rest at the scenario values ----
    for case, inp in CASE_INPUT.items():
        cols = {k: np.full(n, base_vals[k], dtype=float) for k in ac.UQ_INPUTS}
        cols[inp] = marg[inp]
        prices = _evaluate_columns(scenario, base, cols, n, vm, learning_rate_ovr)
        cases[case] = prices
        case_stats[case] = {m: ac.summary_stats(prices[m], TARGET_PRICE) for m in ac.MODES}

    # ---- accumulated case: all vary together, with correlations ----
    acc_cols = {k: np.array(marg[k], dtype=float) for k in ac.UQ_INPUTS}
    corr = CORRELATIONS if CORRELATIONS_ON else {}
    acc_cols = ac.induce_rank_correlation(acc_cols, corr, rng)
    acc_prices = _evaluate_columns(scenario, base, acc_cols, n, vm, learning_rate_ovr)
    cases["Accumulated"] = acc_prices
    case_stats["Accumulated"] = {m: ac.summary_stats(acc_prices[m], TARGET_PRICE) for m in ac.MODES}

    # Deterministic reference row (same base as the sampled cases: storage and the
    # as-typed WACC are already applied), so it equals the deterministic sheet and
    # the sensitivity baseline.
    det = ac.evaluate_deterministic(scenario, base, vintage_mult=vm,
                                    occ_1st=occ_1st_ovr,
                                    total_om_value=total_om_ovr,
                                    wacc_real_value=wacc_real_ovr,
                                    learning_rate_value=learning_rate_ovr)

    # ---- derived distribution parameters, per sampled input (for the Inputs sheet) ----
    z_p = ac.Z_FOR_PERCENTILE[CONSERVATIVE_PERCENTILE]
    params = {}
    for key in ("occ", "om", "fuel", "wacc"):
        a, m, b = anchors[key]
        mu, sig = _lognormal_override(key) if key in ("occ", "om") else (None, None)
        params[key] = ac.dist_params(DIST[key], a, m, b, z_p=z_p, mu=mu, sigma=sig)
    params["duration"] = ac.dist_params("Discrete", 0, 0, 0, pmf=anchors["pmf"])

    return {
        "scenario": scenario, "base": base, "n": n,
        "cases": cases, "case_stats": case_stats, "deterministic": det,
        "learning_rate": lr, "anchors": anchors, "dist": dict(DIST),
        "params": params,
    }


# ======================================================================= #
#  Excel output
# ======================================================================= #
def _fmts(wb):
    return {
        "title": wb.add_format({"bold": True, "font_size": 15}),
        "h1": wb.add_format({"bold": True, "font_size": 12, "font_color": "#1F3864"}),
        "hdr": wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "border": 1, "align": "center", "valign": "vcenter"}),
        "cell": wb.add_format({"border": 1}),
        "num": wb.add_format({"border": 1, "num_format": "0.00"}),
        "num3": wb.add_format({"border": 1, "num_format": "0.000"}),
        "pct": wb.add_format({"border": 1, "num_format": "0.0%"}),
        "lbl": wb.add_format({"bold": True}),
        "wrap": wb.add_format({"text_wrap": True, "valign": "top"}),
        "money": wb.add_format({"border": 1, "num_format": "$#,##0"}),
    }


def _write_overview(wb, f, results, n, seed, uprate_note=True):
    ws = wb.add_worksheet("Overview")
    ws.set_column("A:A", 34)
    ws.set_column("B:F", 16)
    ws.write("A1", "APEX - Uncertainty Quantification (Monte Carlo)", f["title"])
    rows = [
        ("Generated", time.strftime("%Y-%m-%d %H:%M:%S")),
        ("Monte Carlo scenarios (N)", n),
        ("RNG seed", seed),
        ("Conservative anchor percentile (Lognormal)", CONSERVATIVE_PERCENTILE),
        ("Target price for P(>target), $/MWh", TARGET_PRICE),
        ("Input correlations", "ON" if CORRELATIONS_ON else "OFF"),
        ("Prices reported", "Phased DCF prices ($/MWh)"),
    ]
    r = 2
    for k, v in rows:
        ws.write(r, 0, k, f["lbl"])
        ws.write(r, 1, v)
        r += 1
    r += 1
    ws.write(r, 0, "Cases produced per scenario", f["h1"]); r += 1
    for line in (
        "Five INDIVIDUAL cases - each varies ONE input, others held at the scenario's deterministic values:",
        "   OCC only, O&M only, Fuel only, Duration only, WACC only.",
        "One ACCUMULATED case - all inputs vary together (with correlations).",
        "Compare the individual spreads to see which input drives the uncertainty.",
    ):
        ws.write(r, 0, line); r += 1
    r += 1
    ws.write(r, 0, "Distributions in use (set in the workbook)", f["h1"]); r += 1
    for k in ac.UQ_INPUTS:
        ws.write(r, 0, "   %s" % {"occ": "OCC", "om": "Total O&M", "fuel": "Fuel",
                                  "wacc": "Real WACC", "duration": "Construction duration"}[k])
        ws.write(r, 1, "Discrete" if k == "duration" else DIST[k]); r += 1
    r += 1
    ws.write(r, 0, "Method notes", f["h1"]); r += 1
    for line in (
        "- Sampled OCC/O&M/fuel are injected before APEX multipliers; learning,",
        "  multi-unit, CFF, phasing and residual value are APEX's own math.",
        "- Fixed O&M is derived as (total O&M - VOM); VOM is not sampled.",
        "- Learning rate is read from APEX, not sampled (no OCC-LR correlation).",
        "- Correlations apply to the Accumulated case only (the figure that varies",
        "  all inputs together); the five single-input cases use no correlation.",
        "- Correlations are imposed directly with a Gaussian copula: every one of",
        "  the N draws is kept and reshaped to the target correlation. (Some methods",
        "  instead throw away - 'reject' - draws that don't fit, which wastes draws",
        "  and gives fewer than N; this method does not, so you always get exactly N.)",
    ):
        ws.write(r, 0, line); r += 1
    r += 2
    if uprate_note:
        ws.write(r, 0, "Uprate", f["h1"]); r += 1
        ws.set_row(r, 110)
        ws.merge_range(r, 0, r, 5, ac.UPRATE_NOTE, f["wrap"])


def _write_inputs_sheet(wb, f, res):
    scn = res["scenario"]
    ws = wb.add_worksheet(f"{SCENARIO_TITLE[scn]} Inputs")
    ws.set_column("A:A", 40)
    ws.set_column("B:E", 16)
    ws.write("A1", f"{SCENARIO_TITLE[scn]} - uncertainty inputs (as used)", f["title"])
    a = res["anchors"]
    base = res["base"]
    tech = base.technical
    r = 2
    ws.write(r, 0, "Baseline plant", f["h1"]); r += 1
    # NOTE: PPA duration, the deterministic real WACC and the learning rate are
    # deliberately NOT shown here (per the UQ spec). WACC is sampled (its anchors
    # appear below); PPA duration and learning rate live on the deterministic
    # sheet and are not UQ inputs.
    for k, v in (("Unit capacity (MWe)", tech.unit_capacity_mwe),
                 ("Number of units", tech.n_units),
                 ("DC peak load (MWe)", base.resolved_dc_peak_load_mwe())):
        ws.write(r, 0, k, f["lbl"]); ws.write(r, 1, v); r += 1
    r += 1

    ws.write(r, 0, "Distribution anchors & chosen shape", f["h1"]); r += 1
    ws.write(r, 0, "Lognormal is a 2-parameter shape: only Moderate (= median) and "
                   "Conservative (= upper) are used; the Advanced/Min cell is left "
                   "blank. All other shapes use all three anchors.")
    r += 1
    ws.write_row(r, 0, ["Input", "Advanced/Min", "Moderate/Mode",
                        "Conservative/Max", "Distribution"], f["hdr"]); r += 1
    r = ac.write_anchor_row(ws, f, r, "OCC first-unit ($/kWe)", res["dist"]["occ"],
                            a["occ"], num_fmt="num")
    r = ac.write_anchor_row(ws, f, r, "Total O&M ($/MWh)", res["dist"]["om"],
                            a["om"], num_fmt="num3")
    r = ac.write_anchor_row(ws, f, r, "Fuel ($/MWh)", res["dist"]["fuel"],
                            a["fuel"], num_fmt="num3")
    r = ac.write_anchor_row(ws, f, r, "Real WACC", res["dist"]["wacc"],
                            a["wacc"], num_fmt="num3")
    r += 1

    ws.write(r, 0, "Construction-duration PMF (discrete only)", f["h1"]); r += 1
    ws.write_row(r, 0, ["Years", "Probability"], f["hdr"]); r += 1
    for yr in sorted(a["pmf"]):
        ws.write(r, 0, yr, f["cell"]); ws.write(r, 1, a["pmf"][yr], f["pct"]); r += 1
    r += 2

    # ---- derived distribution parameters (read-only; what the sampler uses) ----
    ws.write(r, 0, "Distribution parameters (derived from the anchors)", f["h1"]); r += 1
    ws.write(r, 0, "These are computed from the Advanced/Moderate/Conservative "
                   "anchors above (editable on the dashboard Inputs tab).")
    r += 1
    ws.write(r, 0, "For Lognormal, mu & sigma are log-space params derived from "
                   "Moderate (=median) and Conservative; you may override them on "
                   "the dashboard (advanced; not recommended).")
    r += 1
    ws.write_row(r, 0, ["Input", "Distribution", "Native parameters",
                        "Mean", "SD", "Min (~p1)", "Max (~p99)"], f["hdr"]); r += 1
    param_labels = {"occ": "OCC first-unit ($/kWe)", "om": "Total O&M ($/MWh)",
                    "fuel": "Fuel ($/MWh)", "wacc": "Real WACC",
                    "duration": "Construction duration (yr)"}
    for key in ("occ", "om", "fuel", "wacc", "duration"):
        p = res["params"][key]
        native = "; ".join("%s=%.4g" % (nm, val) for nm, val in p["native"])
        dist_name = "Discrete" if key == "duration" else res["dist"][key]
        ws.write(r, 0, param_labels[key], f["cell"])
        ws.write(r, 1, dist_name, f["cell"])
        ws.write(r, 2, native, f["cell"])
        ws.write(r, 3, p["mean"], f["num"])
        ws.write(r, 4, p["sd"], f["num"])
        ws.write(r, 5, p["min"], f["num"])
        ws.write(r, 6, p["max"], f["num"])
        r += 1
    ws.set_column("C:C", 42)
    r += 1

    ws.write(r, 0, "Lognormal spread (if used) set by Conservative = %s (z=%.3f)."
             % (CONSERVATIVE_PERCENTILE, ac.Z_FOR_PERCENTILE[CONSERVATIVE_PERCENTILE]))
    r += 1
    ws.write(r, 0, "Correlations: " + ("ON - " if CORRELATIONS_ON else "OFF - ")
             + ", ".join("%s~%s=%.2f" % (a_, b_, rho)
                         for (a_, b_), rho in CORRELATIONS.items()))





def _write_results_sheet(wb, f, res):
    scn = res["scenario"]
    title = SCENARIO_TITLE[scn]
    sheet = f"{title} Results"
    ws = wb.add_worksheet(sheet)
    data_name = f"{title} Data"
    data_ws = wb.add_worksheet(data_name)
    data_ws.set_column("A:AZ", 12)
    ws.set_column("A:A", 24)
    ws.set_column("B:I", 12)

    ws.write("A1", f"{title} - price distributions ($/MWh, phased)", f["title"])
    ws.write("A2", "Individual cases vary ONE input; Accumulated varies all. "
                   "Charts below are shown for all four pricing modes.", f["lbl"])

    # ---- full stats table: 6 cases x 4 modes (unchanged) ----
    metrics = ["P10", "P50", "Mean", "P90", "Std", "Min", "Max", "P_gt_target"]
    headers = ["Case / Mode", "P10", "P50", "Mean", "P90", "Std", "Min", "Max",
               f"P (>${TARGET_PRICE:.0f})"]
    r = 3
    for case in UQ_CASES:
        ws.write(r, 0, case, f["h1"]); r += 1
        ws.write_row(r, 0, headers, f["hdr"]); r += 1
        for m in ac.MODES:
            s = res["case_stats"][case][m]
            ws.write(r, 0, ac.MODE_LABELS[m], f["cell"])
            for c, met in enumerate(metrics, start=1):
                fmt = f["pct"] if met == "P_gt_target" else f["num"]
                ws.write(r, c, s[met], fmt)
            r += 1
        r += 1
    ws.write(r, 0, "Deterministic", f["lbl"])
    for i, m in enumerate(ac.MODES):
        ws.write(r, 1 + i, res["deterministic"][m], f["num"])
    ws.write(r, 5, "<- plain APEX run", f["lbl"])
    r += 1
    ws.write(r, 0, "In each single-input case the other inputs are held at this scenario's "
                   "deterministic values (the values behind the Deterministic row).")
    r += 1
    ws.write(r, 0, "The varied input is drawn from its distribution, whose centre is the "
                   "literature anchor (e.g. real WACC 3.5/5.5/8.5 %) rather than the "
                   "scenario value, so a case's P50 can differ from the Deterministic row.")

    # ---- charts for ALL four modes (shared helper in common.py) ----
    ac.write_mode_charts(wb, ws, data_ws, data_name, title, res,
                         UQ_CASES, start_row=r + 3)




def _write_uprate_sheets(wb, f):
    for suffix in ("Inputs", "Results"):
        ws = wb.add_worksheet(f"Uprate {suffix}")
        ws.set_column("A:A", 100)
        ws.write("A1", f"Uprate - {suffix}", f["title"])
        ws.set_row(2, 160)
        ws.write(2, 0, ac.UPRATE_NOTE, f["wrap"])


def write_workbook(results, out_path, n, seed, uprate_note=True):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb = xlsxwriter.Workbook(out_path)
    f = _fmts(wb)
    _write_overview(wb, f, results, n, seed, uprate_note=uprate_note)
    for res in results:
        _write_inputs_sheet(wb, f, res)
        _write_results_sheet(wb, f, res)
    if uprate_note:
        _write_uprate_sheets(wb, f)
    wb.close()
    return out_path


# ======================================================================= #
def summary(results) -> dict:
    """JSON-ready summary of run_scenario results: the Deterministic row and the
    P10/P50/Mean/P90/Std/Min/Max (and P above target) of every case and mode."""
    return {
        res["scenario"]: {
            "deterministic": {m: float(v) for m, v in res["deterministic"].items()},
            "cases": {case: {m: {k: float(v) for k, v in stats.items()}
                             for m, stats in modes.items()}
                      for case, modes in res["case_stats"].items()},
            "n": res["n"],
        }
        for res in results
    }


def main(argv=None):
    global CONSERVATIVE_PERCENTILE, TARGET_PRICE, CORRELATIONS_ON, VINTAGE_MULT_OVERRIDE
    global STORAGE_ENABLED, STORAGE_FORCE_OFF

    p = argparse.ArgumentParser(prog="apex uq",
                                description="APEX uncertainty quantification (Monte Carlo).")
    p.add_argument("--input", default=None,
                   help="scenario JSON to start from; fields it leaves out take the "
                        "scenario defaults, and the flags below apply on top")
    p.add_argument("--json-out", dest="json_out", default=None,
                   help="also write a JSON summary of the results to this file")
    p.add_argument("--n", type=int, default=N_ITER_DEFAULT, help="number of scenarios")
    p.add_argument("--seed", type=int, default=SEED_DEFAULT, help="RNG seed")
    p.add_argument("--out", default="APEX_UQ_results.xlsx",
                   help="output .xlsx (default: APEX_UQ_results.xlsx in the current folder)")
    # Distribution / reporting knobs (also settable from the interactive workbook).
    p.add_argument("--percentile", choices=list(ac.Z_FOR_PERCENTILE),
                   default=None, help="Conservative anchor percentile (P75/P80/P85/P90)")
    p.add_argument("--target", type=float, default=None,
                   help="target price for P(price > target), $/MWh")
    p.add_argument("--correlations", choices=["on", "off"], default=None,
                   help="turn input correlations on or off")
    # Per-input distribution-shape choices (dropdowns in the workbook).
    p.add_argument("--dist-occ", dest="dist_occ", default=None,
                   help="OCC distribution (%s)" % " / ".join(ac.DIST_CHOICES["occ"]))
    p.add_argument("--dist-om", dest="dist_om", default=None,
                   help="O&M distribution (%s)" % " / ".join(ac.DIST_CHOICES["om"]))
    p.add_argument("--dist-fuel", dest="dist_fuel", default=None,
                   help="Fuel distribution (%s)" % " / ".join(ac.DIST_CHOICES["fuel"]))
    p.add_argument("--dist-wacc", dest="dist_wacc", default=None,
                   help="WACC distribution (%s)" % " / ".join(ac.DIST_CHOICES["wacc"]))
    # Editable correlation values (used only in the Accumulated case).
    p.add_argument("--corr-occ-duration", dest="corr_occ_duration", type=float, default=None)
    p.add_argument("--corr-occ-wacc", dest="corr_occ_wacc", type=float, default=None)
    p.add_argument("--corr-duration-wacc", dest="corr_duration_wacc", type=float, default=None)
    # Editable anchor overrides (Advanced/Moderate/Conservative) per input.
    for key in ("occ", "om", "fuel", "wacc"):
        p.add_argument("--%s-adv" % key, dest="%s_adv" % key, type=float, default=None,
                       help="%s Advanced/Min anchor" % key.upper())
        p.add_argument("--%s-mod" % key, dest="%s_mod" % key, type=float, default=None,
                       help="%s Moderate/Mode anchor" % key.upper())
        p.add_argument("--%s-con" % key, dest="%s_con" % key, type=float, default=None,
                       help="%s Conservative/Max anchor" % key.upper())
    # Advanced Lognormal log-space overrides (both must be given to take effect).
    for key in ("occ", "om"):
        p.add_argument("--mu-%s" % key, dest="mu_%s" % key, type=float, default=None,
                       help="%s Lognormal mu (log-space); advanced override" % key.upper())
        p.add_argument("--sigma-%s" % key, dest="sigma_%s" % key, type=float, default=None,
                       help="%s Lognormal sigma (log-space); advanced override" % key.upper())
    # Construction-duration PMF override: one probability per year (3..10). Any
    # years given REPLACE the scenario default PMF; they must sum to 1.
    for yr in range(3, 11):
        p.add_argument("--pmf-%d" % yr, dest="pmf_%d" % yr, type=float, default=None,
                       help="probability of a %d-year build (duration PMF override)" % yr)
    p.add_argument("--no-uprate-note", dest="no_uprate_note", action="store_true",
                   help="omit the 'Uprate' placeholder note sheets (uprate now has "
                        "its own dedicated workbook)")
    p.add_argument("--storage", dest="storage", action="store_true",
                   help="include the BESS storage adder (off by default, like the engine and the workbook; the dashboard passes this when BESS_ENABLED = Yes)")
    p.add_argument("--no-storage", dest="no_storage", action="store_true",
                   help="exclude the BESS storage adder from the deterministic "
                        "reference row (matches the sheet when storage is off)")
    ac.add_baseline_args(p)
    args = p.parse_args(argv)
    if args.n < 2:
        p.error("--n must be at least 2 (the sample standard deviation needs two or more scenarios)")

    # Apply any CLI overrides onto the module CONFIG (None => keep the default).
    if args.percentile is not None:
        CONSERVATIVE_PERCENTILE = args.percentile
    if args.target is not None:
        TARGET_PRICE = args.target
    if args.correlations is not None:
        CORRELATIONS_ON = (args.correlations == "on")
    if getattr(args, "vintage_mult", None) is not None:
        VINTAGE_MULT_OVERRIDE = args.vintage_mult
    STORAGE_ENABLED = getattr(args, "storage", False) and not getattr(args, "no_storage", False)
    STORAGE_FORCE_OFF = getattr(args, "no_storage", False)
    for key, val in (("occ", args.dist_occ), ("om", args.dist_om),
                     ("fuel", args.dist_fuel), ("wacc", args.dist_wacc)):
        if val is not None:
            DIST[key] = _canonical_dist(key, val)
    if args.corr_occ_duration is not None:
        CORRELATIONS[("occ", "duration")] = args.corr_occ_duration
    if args.corr_occ_wacc is not None:
        CORRELATIONS[("occ", "wacc")] = args.corr_occ_wacc
    if args.corr_duration_wacc is not None:
        CORRELATIONS[("duration", "wacc")] = args.corr_duration_wacc
    # Anchor overrides (only the sub-keys that were actually provided).
    for key in ("occ", "om", "fuel", "wacc"):
        ov = {}
        if getattr(args, "%s_adv" % key) is not None: ov["a"] = getattr(args, "%s_adv" % key)
        if getattr(args, "%s_mod" % key) is not None: ov["m"] = getattr(args, "%s_mod" % key)
        if getattr(args, "%s_con" % key) is not None: ov["b"] = getattr(args, "%s_con" % key)
        if ov:
            ANCHOR_OVERRIDES[key] = ov
    # Lognormal mu/sigma overrides (need BOTH to take effect).
    for key in ("occ", "om"):
        mu = getattr(args, "mu_%s" % key)
        sig = getattr(args, "sigma_%s" % key)
        if mu is not None and sig is not None:
            LOGNORMAL_OVERRIDES[key] = {"mu": mu, "sigma": sig}
        elif (mu is not None) ^ (sig is not None):
            print("  NOTE: both --mu-%s and --sigma-%s are needed to override "
                  "Lognormal params; ignoring the partial one." % (key, key))
    # Construction-duration PMF override (any years given replace the default).
    pmf_ov = {}
    for yr in range(3, 11):
        p_yr = getattr(args, "pmf_%d" % yr)
        if p_yr is not None and p_yr > 0:
            pmf_ov[yr] = float(p_yr)
    if pmf_ov:
        total = sum(pmf_ov.values())
        if abs(total - 1.0) > 1e-6:
            raise SystemExit(
                "Construction-duration probabilities must sum to 1 "
                "(got %.4f over years %s). Fix the duration PMF cells so the "
                "probabilities add to 1 (or 100%%)." % (total, sorted(pmf_ov)))
        PMF_OVERRIDE.update(pmf_ov)

    print(f"APEX Uncertainty Quantification  (N={args.n}, seed={args.seed}, "
          f"percentile={CONSERVATIVE_PERCENTILE}, target={TARGET_PRICE})")
    print("  distributions: " + ", ".join("%s=%s" % (k.upper(), DIST[k])
                                           for k in ("occ", "om", "fuel", "wacc")))
    rng = np.random.default_rng(args.seed)
    overrides = ac.overrides_from_args(args)
    results = []
    for scn in args.scenarios:
        t = time.time()
        print(f"  running {SCENARIO_TITLE[scn]} ...", end="", flush=True)
        base_input = ac.load_base(args.input, scn) if args.input else None
        res = run_scenario(scn, args.n, rng, overrides, base_input=base_input)
        acc = res["case_stats"]["Accumulated"]
        print(f" done ({time.time() - t:.1f}s)  "
              + "  ".join("%s P50=%.1f" % (m.upper(), acc[m]["P50"]) for m in ac.MODES))
        results.append(res)
    print("  Uprate: not part of this tool; run `apex uprate-uq`.")

    out = write_workbook(results, os.path.expanduser(args.out), args.n, args.seed,
                         uprate_note=False)
    print(f"\nWrote {os.path.abspath(out)}")
    if args.json_out:
        json_path = os.path.abspath(os.path.expanduser(args.json_out))
        os.makedirs(os.path.dirname(json_path), exist_ok=True)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(summary(results), f, indent=2)
        print(f"Wrote {json_path}")
    print("Open it and see the '<Scenario> Results' sheets for distributions & charts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build the standalone reliability report workbook.

The workbook contains a Summary sheet and a Monthly Profile sheet. Summary
labels are unique and recommendation fields remain present when no candidate
fleet meets the target, providing a stable structure for downstream readers.
"""

from __future__ import annotations

from dataclasses import dataclass

import xlsxwriter

from apex.reliability import calculator as calc
from apex.reliability.calculator import RECOMMENDATION_BASES, RecommendationBasis
from apex.reliability.inputs import ReliabilityInputs
from apex.version import default_filename

DEFAULT_OUTPUT = default_filename("Reliability")

NOT_AVAILABLE = "N/A"


@dataclass(frozen=True)
class ReliabilityReportOptions:
    """Configure reliability workbook generation and fleet assessment.

    ``total_units`` selects an explicit fleet for the selected-fleet summary and
    monthly profile. ``max_reserves`` limits the reserve-unit recommendation
    search. ``recommendation_basis`` selects the rule used to assess candidate
    fleets.
    """
    total_units: int | None = None
    max_reserves: int = 5
    recommendation_basis: RecommendationBasis = "legacy_mature"

    def __post_init__(self) -> None:
        if self.total_units is not None and self.total_units < 0:
            raise ValueError("total_units must be non-negative")
        if self.max_reserves < 0:
            raise ValueError("max_reserves must be non-negative")
        if self.recommendation_basis not in RECOMMENDATION_BASES:
            raise ValueError(
                "recommendation_basis must be one of "
                f"{list(RECOMMENDATION_BASES)}; "
                f"got {self.recommendation_basis!r}"
            )


def _formats(wb):
    return {
        "header": wb.add_format({"bold": True, "bg_color": "#4F81BD",
                                 "font_color": "white", "border": 1,
                                 "align": "center"}),
        "sub": wb.add_format({"bold": True, "bg_color": "#BFBFBF", "border": 1}),
        "label": wb.add_format({"bg_color": "#DCE6F1", "border": 1}),
        "text": wb.add_format({"bg_color": "#FFFFCC", "border": 1}),
        # 7 dp for assessed reliability, 5 dp for high-nines targets/inputs,
        # 2 dp for ordinary outage rates.
        "rel": wb.add_format({"border": 1, "num_format": "0.0000000%"}),
        "pct5": wb.add_format({"border": 1, "num_format": "0.00000%"}),
        "pct": wb.add_format({"border": 1, "num_format": "0.00%"}),
        "num": wb.add_format({"border": 1, "num_format": "#,##0"}),
        "sci": wb.add_format({"border": 1, "num_format": "0.00E+00"}),
    }


def build_reliability_workbook(inp: ReliabilityInputs,
                               out_path: str = DEFAULT_OUTPUT,
                               *,
                               options: ReliabilityReportOptions | None = None,
                               ) -> str:
    """Write the standalone reliability workbook to out_path; return the path."""
    opts = options or ReliabilityReportOptions()
    wb = xlsxwriter.Workbook(out_path)
    try:
        fmt = _formats(wb)
        _write_summary(wb, fmt, inp, opts)
        _write_monthly_profile(wb, fmt, inp, opts)
    finally:
        wb.close()
    return out_path


def _write_summary(wb, fmt, inp: ReliabilityInputs,
                   opts: ReliabilityReportOptions) -> None:
    basis = opts.recommendation_basis
    ws = wb.add_worksheet("Summary")
    ws.set_column("A:A", 48)
    ws.set_column("B:D", 22)

    row_index = 0

    def row(label, value, kind=None):
        nonlocal row_index
        ws.write(row_index, 0, label, fmt["label"])
        # Text placeholders never carry a numeric format.
        style = fmt["text"] if (kind is None or isinstance(value, str)) else fmt[kind]
        ws.write(row_index, 1, value, style)
        row_index += 1

    def section(title):
        nonlocal row_index
        ws.merge_range(row_index, 0, row_index, 3, title, fmt["sub"])
        row_index += 1

    ws.merge_range(row_index, 0, row_index, 3,
                   "Multi-Unit Supply Reliability - Summary", fmt["header"])
    row_index += 1

    # ----------------------------------------------------------- inputs
    section("Inputs")
    diesel_label = ("Diesel Unavailability (Continuous Duty)" if inp.is_secondary()
                    else "Diesel Fail to Start (Standby Duty)")
    for label, value, kind in [
        ("Nuclear Role", inp.nuclear_role, None),
        ("Target Reliability", inp.target_reliability, "pct5"),
        ("Grid Reliability", inp.grid_reliability, "pct5"),
        ("Peak Demand (MW)", inp.peak_demand_mw, "num"),
        ("Reactor Size (MW)", inp.reactor_size_mw, "num"),
        ("Nuclear Units (Full-Load Derived)", inp.num_units(), "num"),
        ("Nuclear Capacity Required (MW)", inp.nuclear_capacity_required_mw(), "num"),
        ("Base Units Needed (Load)", calc.base_units_needed(inp), "num"),
        ("Nuc Forced Outage Rate", inp.nuc_forced_outage_rate, "pct"),
        ("Refueling Cycle (Months)", inp.refueling_cycle_months, "num"),
        ("Refueling Duration (Mo)", inp.refueling_duration_months, "num"),
        ("Grid Import Capacity (MW)", inp.grid_import_capacity_mw, "num"),
        ("Diesel Total Capacity (MW)", inp.diesel_total_capacity_mw, "num"),
        (diesel_label, inp.diesel_probability_used, "pct"),
        ("Project Duration (Years)", inp.project_duration_years, "num"),
        ("Commissioning Interval (Mo)", inp.commissioning_interval_months, "num"),
        ("First Nuclear Start Year", inp.first_nuclear_start_year, "num"),
        ("Starting Nuclear Batch", inp.starting_nuclear_batch, "num"),
    ]:
        row(label, value, kind)

    row("Reliability Model",
        "Secondary: failure when nuclear+grid+diesel available MW < peak demand."
        if inp.is_secondary() else
        "Primary (legacy): nuclear carries the load; grid+diesel cover the "
        "whole-reactor outage deficit.")
    row("Recommendation Basis", basis)

    # ------------------------------------------- base fleet (Reserve 0)
    section("Base Fleet (Reserve 0)")
    base = calc.scenario_for_reserve(inp, 0, basis)
    base_wm, _base_wm_active, base_wm_rel = calc.worst_month_details(
        inp, base.total_units)
    for label, value, kind in [
        ("Base Units Total (incl. Starting Batch)", base.total_units, "num"),
        ("Base Units Active (per Basis)", base.active_units, "num"),
        ("Assessed System Reliability (Base Units)", base.reliability, "rel"),
        ("P(System Failure) (Base Units)", 1.0 - base.reliability, "sci"),
        ("Meets Target? (Base Units)",
         "YES" if base.meets_target(inp.target_reliability) else "NO", None),
        ("Worst Month # (Base Units)", base_wm, "num"),
        ("Worst-Month Reliability (Base Units)", base_wm_rel, "rel"),
        ("Assessed System Reliability (All Units Online)",
         calc.reliability_for_active(inp, base.total_units), "rel"),
    ]:
        row(label, value, kind)

    # ------------------------------------- selected fleet (--total-units)
    if opts.total_units is not None:
        section("Selected Fleet Scenario")
        selected_active, selected_rel = calc.scenario_assessment(
            inp, opts.total_units, basis)
        sel_wm, sel_wm_active, sel_wm_rel = calc.worst_month_details(
            inp, opts.total_units)
        for label, value, kind in [
            ("Selected Fleet Total Units", opts.total_units, "num"),
            ("Selected Fleet Active Units (per Basis)", selected_active, "num"),
            ("Assessed System Reliability (Selected Fleet)", selected_rel, "rel"),
            ("P(System Failure) (Selected Fleet)", 1.0 - selected_rel, "sci"),
            ("Meets Target? (Selected Fleet)",
             "YES" if selected_rel >= inp.target_reliability else "NO", None),
            ("Worst Month # (Selected Fleet)", sel_wm, "num"),
            ("Active Units in Worst Month (Selected Fleet)", sel_wm_active, "num"),
            ("Worst-Month Reliability (Selected Fleet)", sel_wm_rel, "rel"),
        ]:
            row(label, value, kind)

    # ------------------------------------------------------ recommended
    section("Recommended Configuration")
    total_backup_mw = inp.grid_import_capacity_mw + inp.diesel_total_capacity_mw
    rec = calc.recommended_configuration(inp, max_reserves=opts.max_reserves,
                                         basis=basis)
    if rec is None:
        # Same label set as the success path, so the schema is stable.
        row("Reserve Units (Recommended)", NOT_AVAILABLE)
        row("Recommended Total Units",
            f"TARGET NOT MET within {opts.max_reserves} reserve unit(s)")
        row("Recommended Active Units (per Basis)", NOT_AVAILABLE)
        row("Total Nuclear Capacity (MW) (Recommended)", NOT_AVAILABLE)
        row("Total Backup Capacity (MW) (Recommended)", total_backup_mw, "num")
        row("Assessed System Reliability (Recommended Total Units)", NOT_AVAILABLE)
        row("P(System Failure) (Recommended Total Units)", NOT_AVAILABLE)
        row("Worst Month # (Recommended Total Units)", NOT_AVAILABLE)
        row("Worst-Month Reliability (Recommended Total Units)", NOT_AVAILABLE)
    else:
        rec_wm, _rec_wm_active, rec_wm_rel = calc.worst_month_details(
            inp, rec.total_units)
        for label, value, kind in [
            ("Reserve Units (Recommended)", rec.reserve_units, "num"),
            ("Recommended Total Units", rec.total_units, "num"),
            ("Recommended Active Units (per Basis)", rec.active_units, "num"),
            ("Total Nuclear Capacity (MW) (Recommended)",
             rec.total_units * inp.reactor_size_mw, "num"),
            ("Total Backup Capacity (MW) (Recommended)", total_backup_mw, "num"),
            ("Assessed System Reliability (Recommended Total Units)",
             rec.reliability, "rel"),
            ("P(System Failure) (Recommended Total Units)",
             1.0 - rec.reliability, "sci"),
            ("Worst Month # (Recommended Total Units)", rec_wm, "num"),
            ("Worst-Month Reliability (Recommended Total Units)",
             rec_wm_rel, "rel"),
        ]:
            row(label, value, kind)

    # ---------------------------------------------- scenario comparison
    section("Scenario Comparison (Base + Reserves)")
    for col, head in enumerate(["Reserves", "Total Units", "Active Units",
                                "Assessed Reliability"]):
        ws.write(row_index, col, head, fmt["header"])
    row_index += 1
    for scenario in calc.fleet_scenarios(inp, opts.max_reserves, basis):
        ws.write(row_index, 0, scenario.reserve_units, fmt["num"])
        ws.write(row_index, 1, scenario.total_units, fmt["num"])
        ws.write(row_index, 2, scenario.active_units, fmt["num"])
        ws.write(row_index, 3, scenario.reliability, fmt["rel"])
        row_index += 1


def _write_monthly_profile(wb, fmt, inp: ReliabilityInputs,
                           opts: ReliabilityReportOptions) -> None:
    wp = wb.add_worksheet("Monthly Profile")
    wp.set_column("A:A", 10)
    wp.set_column("B:E", 20)
    for c, head in enumerate(["Month", "Commissioned Units", "Refueling Units",
                              "Active Units", "Assessed Reliability"]):
        wp.write(0, c, head, fmt["header"])

    units = opts.total_units  # None -> calculator falls back to the base fleet
    commissioned = calc.active_units_by_month(inp, units)
    refueling = calc.refueling_units_by_month(inp, units)
    active = calc.active_units_after_refueling_by_month(inp, units)
    profile = calc.monthly_availability(inp, units)

    for i, (com, ref, act, rel) in enumerate(
            zip(commissioned, refueling, active, profile), start=1):
        wp.write(i, 0, i, fmt["num"])
        wp.write(i, 1, com, fmt["num"])
        wp.write(i, 2, ref, fmt["num"])
        wp.write(i, 3, act, fmt["num"])
        wp.write(i, 4, rel, fmt["rel"])

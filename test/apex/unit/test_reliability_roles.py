"""Primary/Secondary nuclear-role contract."""
from __future__ import annotations
from pathlib import Path

import pytest

from apex.reliability import ReliabilityInputs
from apex.reliability import calculator as calc
TUTORIAL_DIR = Path(__file__).resolve().parents[3] / "tutorial" / "apex"

def secondary(**kw) -> ReliabilityInputs:
    base = dict(nuclear_role="Secondary", peak_demand_mw=1000, reactor_size_mw=100,
                grid_import_capacity_mw=300, diesel_total_capacity_mw=100,
                nuc_forced_outage_rate=0.02, grid_reliability=0.999985,
                diesel_fail_to_start=0.01, refueling_duration_months=0)
    base.update(kw)
    return ReliabilityInputs(**base)


# --- role contract -------------------------------------------------------
@pytest.mark.parametrize("given,expected",
                         [("Primary", "Primary"), ("primary", "Primary"),
                          ("Secondary", "Secondary"), ("SECONDARY", "Secondary")])
def test_role_spellings_normalize(given, expected):
    assert ReliabilityInputs(nuclear_role=given).nuclear_role == expected


@pytest.mark.parametrize("alias", ["Backup", "Peaking"])
def test_deprecated_aliases_warn_and_map_to_secondary(alias):
    with pytest.warns(DeprecationWarning):
        assert ReliabilityInputs(nuclear_role=alias).nuclear_role == "Secondary"


def test_bad_role_rejected():
    with pytest.raises(ValueError):
        ReliabilityInputs(nuclear_role="Tertiary")


@pytest.mark.parametrize("kwargs", [
    {"grid_reliability": 1.5}, {"reactor_size_mw": 0}, {"peak_demand_mw": -1},
    {"starting_nuclear_batch": 0}, {"commissioning_interval_months": 0},
    {"first_nuclear_start_year": 0}, {"diesel_forced_outage_rate": -0.1},
    {"refueling_cycle_months": 12, "refueling_duration_months": 13},
])
def test_invalid_inputs_rejected(kwargs):
    with pytest.raises(ValueError):
        ReliabilityInputs(**kwargs)


# --- sizing vs. assessment ----------------------------------------------
def test_num_units_contract_is_role_independent():
    """num_units() stays ceil(D/S); only base_units_needed() is role-aware."""
    inp = secondary()
    assert inp.num_units() == 10
    assert inp.base_units_needed() == 6
    assert inp.nuclear_capacity_required_mw() == 600


def test_primary_base_equals_full_load_units():
    inp = ReliabilityInputs(peak_demand_mw=1050, reactor_size_mw=100)
    assert inp.base_units_needed() == inp.num_units() == 11


def test_secondary_base_can_be_zero():
    inp = secondary(peak_demand_mw=300, grid_import_capacity_mw=300,
                    diesel_total_capacity_mw=100)
    assert inp.base_units_needed() == 0
    assert inp.num_units() == 3


def test_diesel_probability_used_is_role_correct():
    sec = secondary(diesel_fail_to_start=0.01, diesel_forced_outage_rate=0.10)
    assert sec.diesel_probability_used == 0.10
    pri = ReliabilityInputs(diesel_fail_to_start=0.01, diesel_forced_outage_rate=0.10)
    assert pri.diesel_probability_used == 0.01


# --- serialization --------------------------------------------------------
def test_from_dict_rejects_unknown_keys():
    with pytest.raises(ValueError, match="Unknown reliability input key"):
        ReliabilityInputs.from_dict({"peak_demand_mw": 100, "typo_field": 1})


def test_to_dict_includes_optional_none_fields():
    data = secondary().to_dict()
    assert "diesel_forced_outage_rate" in data
    assert data["diesel_forced_outage_rate"] is None


def test_to_dict_round_trips():
    inp = secondary()
    assert ReliabilityInputs.from_dict(inp.to_dict()) == inp


def test_from_json_rejects_non_object_root(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON root must be an object"):
        ReliabilityInputs.from_json(path)


# --- Secondary: the worked example from the specification ----------------
def test_secondary_counts_grid_and_diesel_outages():
    """6x100 + 300 + 100 == 1000 exactly: every source must be available."""
    inp = secondary()
    expected = ((1 - inp.nuc_forced_outage_rate) ** 6
                * inp.grid_reliability
                * (1 - inp.diesel_unavailability))
    assert calc.system_reliability(inp) == pytest.approx(expected, rel=1e-12)
    assert calc.system_reliability(inp) < 1.0   # legacy wrongly reported 100%


def test_secondary_spare_unit_tolerates_one_nuclear_outage():
    """Same config, explicit fleets: 7 units absorb one forced outage, 6 cannot."""
    inp = secondary()
    assert calc.reliability_for_active(inp, 7) > calc.reliability_for_active(inp, 6)


def test_secondary_monotone_in_diesel_capacity_for_fixed_fleet():
    """Hold the fleet constant so only backup capacity varies."""
    low = secondary(diesel_total_capacity_mw=50)
    high = secondary(diesel_total_capacity_mw=200)
    assert calc.reliability_for_active(high, 6) >= calc.reliability_for_active(low, 6)


def test_secondary_with_zero_nuclear_still_models_other_sources():
    inp = secondary(peak_demand_mw=400, grid_import_capacity_mw=300,
                    diesel_total_capacity_mw=100, grid_reliability=0.9,
                    diesel_fail_to_start=0.1)
    assert inp.base_units_needed() == 0
    assert calc.reliability_for_active(inp, 0) == pytest.approx(0.9 * 0.9)


def test_secondary_reliability_in_unit_interval():
    assert 0.0 <= calc.system_reliability(secondary()) <= 1.0


def test_exact_capacity_match_is_not_a_failure():
    """Float slack: 3 * 2.3 == 6.8999999999999995, which must still cover 6.9."""
    assert 3 * 2.3 < 6.9                      # the raw comparison DOES undershoot
    inp = secondary(peak_demand_mw=6.9, reactor_size_mw=2.3,
                    grid_import_capacity_mw=0.0, diesel_total_capacity_mw=0.0,
                    nuc_forced_outage_rate=0.0, grid_reliability=1.0,
                    diesel_fail_to_start=0.0)
    assert calc.p_system_failure_secondary(inp, 3) == 0.0


def test_diesel_forced_outage_rate_overrides_fail_to_start():
    a = secondary(diesel_fail_to_start=0.01)
    b = secondary(diesel_fail_to_start=0.01, diesel_forced_outage_rate=0.10)
    assert calc.system_reliability(b) < calc.system_reliability(a)


def test_negative_active_unit_count_is_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        calc.p_system_failure_secondary(secondary(), -1)


def test_primary_python_path_is_untruncated():
    """20 units at FOR 0.5: the k>=16 tail is material and must be kept."""
    inp = ReliabilityInputs(peak_demand_mw=2000, reactor_size_mw=100,
                            nuc_forced_outage_rate=0.5)
    full = calc.p_system_failure_primary(inp, 20)
    truncated = calc.p_system_failure_primary(
        inp, 20, max_k=calc.LEGACY_MAX_FAIL_STATES)
    assert 0.0 <= truncated < full <= 1.0


def test_negative_max_k_rejected():
    with pytest.raises(ValueError, match="max_k"):
        calc.p_system_failure_primary(ReliabilityInputs(), 10, max_k=-1)


# --- commissioning + refueling -------------------------------------------
def test_refueling_reduces_active_units_before_forced_outages():
    inp = ReliabilityInputs(peak_demand_mw=800, reactor_size_mw=100,
                            refueling_cycle_months=18, refueling_duration_months=1)
    commissioned = calc.active_units_by_month(inp)
    refueling = calc.refueling_units_by_month(inp)
    active = calc.active_units_after_refueling_by_month(inp)
    assert max(refueling) >= 1
    assert all(a == c - r for a, c, r in zip(active, commissioned, refueling))
    assert all(a >= 0 for a in active)


def test_zero_refueling_duration_means_no_outages():
    inp = ReliabilityInputs(refueling_duration_months=0)
    assert set(calc.refueling_units_by_month(inp)) == {0}


def test_explicit_total_units_drives_the_calendar():
    inp = secondary()
    assert calc.active_units_by_month(inp, total_units=9)[-1] == 9
    assert calc.active_units_by_month(inp)[-1] == inp.base_units_needed()


def test_starting_batch_larger_than_fleet_is_clamped():
    inp = ReliabilityInputs(peak_demand_mw=200, reactor_size_mw=100,
                            starting_nuclear_batch=5)
    assert calc.unit_start_months(inp) == [0, 0]


def test_precommissioning_month_can_be_supplied_by_grid():
    """Documented change: pre-commissioning months are no longer forced to 0.0."""
    inp = ReliabilityInputs(peak_demand_mw=100, reactor_size_mw=100,
                            grid_import_capacity_mw=100, grid_reliability=0.9,
                            diesel_total_capacity_mw=0, diesel_fail_to_start=1.0,
                            first_nuclear_start_year=2, nuclear_role="Primary")
    assert calc.monthly_availability(inp)[0] == pytest.approx(0.9)


def test_worst_month_delegates_to_worst_month_details():
    inp = secondary(refueling_duration_months=1)
    month, _active, reliability = calc.worst_month_details(inp)
    assert calc.worst_month(inp) == (month, reliability)


# --- scenarios + recommendation ------------------------------------------
def test_scenario_total_units_honors_starting_batch():
    """Legacy: Total Units = MAX(base + reserves, starting batch)."""
    inp = secondary(starting_nuclear_batch=8)   # base is 6
    assert calc.scenario_total_units(inp, 0) == 8
    assert calc.scenario_total_units(inp, 1) == 8   # MAX collapses, as in legacy
    assert calc.scenario_total_units(inp, 3) == 9


def test_legacy_mature_basis_deducts_refueling_duration_as_units():
    """Reproduces the legacy dimensional quirk: Offline = $B$7 (months)."""
    inp = secondary(refueling_duration_months=2)
    assert calc.scenario_active_units(inp, 10, basis="legacy_mature") == 8
    assert calc.scenario_active_units(inp, 10, basis="all_online") == 10


def test_strict_refueling_basis_matches_legacy_table_3():
    inp = secondary(refueling_cycle_months=18, refueling_duration_months=1)
    assert calc.scenario_active_units(inp, 10, basis="strict_refueling") == 9


def test_scenario_active_units_rejects_worst_month():
    with pytest.raises(ValueError, match="worst_month"):
        calc.scenario_active_units(secondary(), 6, basis="worst_month")


def test_worst_month_scenario_reports_worst_month_active_units():
    """Under 'worst_month' the scenario's active_units is the count IN that
    month, not the total fleet."""
    inp = secondary(refueling_duration_months=1, first_nuclear_start_year=2)
    scenario = calc.scenario_for_reserve(inp, 0, basis="worst_month")
    month, active, reliability = calc.worst_month_details(inp, scenario.total_units)
    assert scenario.active_units == active
    assert scenario.active_units < scenario.total_units   # ramp-up month
    assert scenario.reliability == pytest.approx(reliability)
    assert month >= 1


@pytest.mark.parametrize("basis", calc.RECOMMENDATION_BASES)
def test_every_basis_produces_a_valid_scenario(basis):
    inp = secondary(refueling_duration_months=1)
    scenario = calc.scenario_for_reserve(inp, 0, basis=basis)
    assert 0 <= scenario.active_units <= scenario.total_units
    assert 0.0 <= scenario.reliability <= 1.0
    assert scenario.basis == basis


def test_unknown_basis_rejected():
    with pytest.raises(ValueError, match="recommendation basis"):
        calc.scenario_reliability(secondary(), 6, basis="invalid")  # type: ignore[arg-type]


def test_recommended_configuration_is_first_passing_scenario():
    inp = secondary(target_reliability=0.999, refueling_duration_months=1)
    scenarios = calc.fleet_scenarios(inp, basis="legacy_mature")
    rec = calc.recommended_configuration(inp, basis="legacy_mature")
    assert rec is not None
    index = next(i for i, s in enumerate(scenarios)
                 if s.meets_target(inp.target_reliability))
    assert rec == scenarios[index]
    assert all(not s.meets_target(inp.target_reliability) for s in scenarios[:index])


def test_unreachable_target_returns_none():
    """Every source always down -> reliability is exactly 0 for any fleet."""
    inp = secondary(target_reliability=0.5, nuc_forced_outage_rate=1.0,
                    grid_reliability=0.0, diesel_fail_to_start=1.0,
                    diesel_forced_outage_rate=1.0)
    assert calc.recommended_configuration(inp, max_reserves=5) is None


def test_negative_max_reserves_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        calc.fleet_scenarios(secondary(), max_reserves=-1)

# --- CLI ------------------------------------------------------------------
def test_cli_accepts_canonical_secondary(capsys):
    from apex.reliability.cli import main
    rc = main(["--nuclear-role", "Secondary", "--peak-demand-mw", "1000",
               "--reactor-size-mw", "100", "--summary", "--no-workbook"])
    assert rc == 0 and "Secondary" in capsys.readouterr().out


@pytest.mark.parametrize("role", ["secondary", "SECONDARY"])
def test_cli_normalizes_role_case(role, capsys):
    from apex.reliability.cli import main
    assert main(["--nuclear-role", role, "--summary", "--no-workbook"]) == 0
    assert "Secondary" in capsys.readouterr().out


def test_cli_rejects_unknown_role():
    from apex.reliability.cli import main
    with pytest.raises(SystemExit):
        main(["--nuclear-role", "Tertiary", "--no-workbook"])


@pytest.mark.parametrize("flag", ["--max-reserves", "--total-units"])
def test_cli_rejects_negative_scenario_flags(flag):
    from apex.reliability.cli import main
    with pytest.raises(SystemExit):
        main([flag, "-1", "--no-workbook"])


def test_cli_total_units_reaches_the_workbook(tmp_path):
    import openpyxl
    from apex.reliability.cli import main
    out = tmp_path / "cli.xlsx"
    assert main(["--nuclear-role", "Secondary", "--total-units", "9",
                 "--out", str(out)]) == 0
    ws = openpyxl.load_workbook(out)["Monthly Profile"]
    assert ws.cell(row=ws.max_row, column=2).value == 9


def test_cli_json_then_flag_override(tmp_path, capsys):
    import json as _json
    from apex.reliability.cli import main
    cfg = tmp_path / "inp.json"
    cfg.write_text(_json.dumps({"nuclear_role": "Primary", "peak_demand_mw": 500}),
                   encoding="utf-8")
    assert main(["--json", str(cfg), "--nuclear-role", "Secondary",
                 "--summary", "--no-workbook"]) == 0
    assert "Secondary" in capsys.readouterr().out


def test_cli_reports_bad_json_key(tmp_path, capsys):
    import json as _json
    from apex.reliability.cli import main
    cfg = tmp_path / "bad.json"
    cfg.write_text(_json.dumps({"typo_field": 1}), encoding="utf-8")
    assert main(["--json", str(cfg), "--no-workbook"]) == 2
    assert "Unknown reliability input key" in capsys.readouterr().err


def test_cli_rejects_non_object_json(tmp_path, capsys):
    from apex.reliability.cli import main
    cfg = tmp_path / "list.json"
    cfg.write_text("[1, 2, 3]", encoding="utf-8")
    assert main(["--json", str(cfg), "--no-workbook"]) == 2
    assert "JSON root must be an object" in capsys.readouterr().err


def test_packaged_example_json_files_load():
    assert (
        ReliabilityInputs.from_json(TUTORIAL_DIR / "reliability_example.json").nuclear_role
        == "Primary"
    )
    assert (
        ReliabilityInputs.from_json(
            TUTORIAL_DIR / "reliability_example_secondary.json"
        ).nuclear_role
        == "Secondary"
    )
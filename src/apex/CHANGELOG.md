# Changelog

All notable changes to APEX are recorded here. Format loosely follows
[Keep a Changelog](https://keepachangelog.com/). Newest on top.

## [0.1.1] — unreleased

### Manual
- Technical Documentation updated for the December 2026 OSTI release
  (`src/apex/doc/APEX_manual_ANL.tex`): describes the Python implementation
  only (Excel-mode material removed), adds Section 12 on the uncertainty and
  sensitivity tools, and carries the version number on the title page.
  `MANUAL_REV` follows it.

### Battery storage and uncertainty tools (from GitLab main 4aec08d)
- Optional battery storage (BESS) price adder on all four modes, off by
  default (`StorageInputs`, `ScenarioInput.storage`, `core/storage.py`). The
  battery is sized as a fraction of installed capacity (of the uprated
  capacity for Uprate), replaced every battery life, and a partly used last
  battery is credited at its capital-recovery value, so any PPA term works.
  Turned on with a JSON `"storage"` section, the `--bess*` flags (also on top
  of `--input`) or `StorageInputs(enabled=True)`. Inputs are checked,
  including finite values. Equations: manual Section 8.
- Uncertainty (Monte Carlo) and one-at-a-time sensitivity tools in
  `apex.analysis`: `apex uq`, `apex sensitivity`, `apex uprate-uq` and
  `apex uprate-sensitivity`. Greenfield and C2N runs can start from a scenario
  JSON (`--input`) and write a JSON summary (`--json-out`); from Python use
  `apex.analysis.run_uq` and `run_sensitivity`. Storage follows the scenario.
  The Uprate tools use the scoped standalone model (one PWR unit, EPU,
  100 MWe) and take flags only.
- The Excel dashboard and the formula workbooks that go with these tools stay
  in the GitLab APEX repository.

## [0.1.0] — 2026-12-06 (ACCERT #66, `development` branch)

### Moved into ACCERT
- APEX is now the `apex` package inside ACCERT (`src/apex`) and is installed
  with it. It uses ACCERT's pyproject.toml, requirements.txt and Python
  requirement (3.10 or newer). The tests are in `test/apex`, the examples in
  `tutorial/apex`, and the manual in `src/apex/doc`. New changes are recorded
  in the ACCERT `CHANGELOG.md`.
- The ACCERT bridge is `apex.integration.accert` with an `accert-apex`
  command.
- Removed the Excel mode (`apex/excel/`, `build_combined_excel`,
  `build_reliability_excel`, `combine`, and the `apex excel`,
  `apex reliability-excel` and `apex combine` commands) together with its
  tests. The entries below that mention Excel mode or the legacy builders
  describe the GitLab history only. APEX still writes its summary workbook
  through `apex.reporting`, and the reliability tool writes its own workbook.
- The manual moved from `docs/manual/` to `src/apex/doc/`. The GitLab
  `docs/source/design.md` and `CONTRIBUTING.md` were not brought over.

### Added 
- **Core equation layer** (`apex/core/`), all numeric and validated:
  `finance` (WACC trio, CRF, FCR), `macrs` (PVD), `tax_credits` (ProFinFactor,
  MACRS selection, effective PTC), `occ` (OCC scaling, learning, CFF, TCI),
  `om`, `plant` (CF, generation), `residual`, `datacenter`, `lcoe` (Modes 1–4).
- **Greenfield scenario** fully ported and **validated against the APEX Excel
  results** (correct IRA MACRS: ITC → §48E → 5-yr): Mode 1 = 68.98, Mode 2 = 72.12,
  Mode 3 = 71.93, Mode 4 = 65.75; OCC 6761, TCI 7847, CF 0.927368, GCC 110.
- **100-column annual DCF engine** (`core/dcf.py`; 60-year operating life per unit)
  for the PHASED modes — numeric port of the legacy 'Cash Flow DCF' sheet (per-unit commissioning schedule → per-year
  cashflow arrays → NPV levelization). **Validated to reproduce the legacy
  workbook's phased values exactly** under a matching config (Mode 1 71.05,
  Mode 2 74.57, Mode 3 74.36, Mode 4 67.72).
- **C2N scenario**: retrofit OCC lookup (INL/RPT-22-67964), GCC=0, 1.1× brownfield
  O&M premium; shares the validated engine (`scenarios/_engine.py`).
- **Uprate scenario numeric engine**: full incremental-capacity pricing for
  1U, 2U, 3U, and All strategies, including PWR/BWR classification,
  Default/INL 2025 OCC selection, even-spending CFF, capacity-weighted site
  O&M, standard Modes 1–4, and phased DCF evaluation.
- **Uprate input contract**: added `UprateInputs`, canonical Uprate defaults,
  JSON round-trip support, CLI dispatch, and top-level `run_uprate` and
  `compute_lcoe(..., scenario="uprate")` support.
- **Reliability subpackage** (`apex/reliability/`): supports Primary and
  Secondary nuclear roles, role-aware fleet sizing, nuclear forced outages,
  grid and diesel availability, scheduled refueling, commissioning profiles,
  reserve scenarios, and standalone workbook generation. Exposed through
  `apex.run_reliability`, `apex reliability`, `apex-reliability`, and
  `python -m apex.reliability`.
- **Reporting** (`apex/reporting/`): `write_summary_workbook` emits an APEX
  results workbook (resolved inputs + 4 modes + key metrics).
- **Excel mode** (`apex/excel/`): vendored copies of the original builders produce
  the full formula - driven workbooks based on the legacy generators —
  `apex.build_combined_excel` (one workbook: Greenfield + C2N + Uprate calculators,
  DCF sheets, shared ACCERT interface sheet) and `apex.build_reliability_excel`
  (standalone reliability workbook). CLI: `apex excel`, `apex reliability-excel`.
- Core and scenario modules cite the applicable APEX Technical Documentation
  section; the cross-reference is summarized in `docs/source/design.md`.
- Public API: `run_greenfield`, `run_c2n`, `run_uprate`, `compute_lcoe`, `run_reliability`,
  `build_combined_excel`, `build_reliability_excel`, `combine`; `apex` CLI with
  those subcommands. Stable `ScenarioInput` contract.
- Unit, integration, reliability, and Excel-mode regression tests are included.


### Resolved
- ACCERT bridge capacity and OCC-basis mismatches now stop by default and
  require an explicit `--allow-cost-basis-mismatch` acknowledgement.
- Public numeric inputs reject NaN and infinite values before calculation.
- **MACRS/ITC treatment** confirmed and corrected: ITC → §48E → 5-yr MACRS (new
  nuclear), per IRA. §45U existing-nuclear PTC → 15-yr; §45Y new-nuclear PTC →
  5-yr. The stale 0907 workbook's 15-yr-for-ITC (71.50) was incorrect; the engine
  now matches the legacy *script* (68.98).
- **Phased modes** now computed by the validated 100-column annual DCF timeline,
  with a canonical 60-year operating life per unit (no longer mirror standard).
- **Reliability role handling**: added canonical Primary and Secondary roles.
  Deprecated Backup and Peaking aliases normalize to Secondary.
- **Secondary reliability assessment**: grid and diesel availability are
  enumerated against full facility demand, eliminating the previous
  grid/diesel double credit.
- **Reliability CLI consistency**: `apex reliability`, `apex-reliability`, and
  `python -m apex.reliability` share one parser and calculation path.
- **Legacy workbook references**: role and demand references on
  `Availability_Profile` are explicitly qualified to the `Summary` sheet.

### Known gaps / scoped follow-ups
- **Mode 2 allocation policy (open).** Mode 2 is a hybrid: whole-plant fixed
  cost over contracted MWh, VOM/PTC per contracted MWh in the standard path,
  but the phased DCF divides total-plant PTC by contracted energy, and
  uncontracted merchant revenue is not credited. Standard and phased Mode 2
  differ whenever contracted energy differs from plant generation. Choose
  whole-plant underwrite or contracted-share allocation (fixed cost, PTC and
  merchant surplus together) before changing either path.
- **Phased Mode 3 DC-load cap.** Phased DC consumption is
  `min(units_online x unit_cap, DC_peak) x lambda_DC x 8760`, so a DC peak above
  installed nuclear capacity is capped at that capacity in the phased DCF but
  not in the standard path; phased and standard Mode 3 diverge in that case.
- **Phased construction financing.** The phased DCF captures construction
  financing implicitly through draw timing at the real operating WACC; it does
  not respond to construction WACC, the construction equity premium or the
  after-tax treatment of construction interest (Option 1, documented; legacy
  Excel parity kept for Modes 1, 2 and 4).
- Independent equation-level ATB benchmark tests (expected values computed
  outside APEX) are not yet in the suite; current parity tests are regression
  locks against the legacy workbook.
- The numeric engine and formula-driven legacy Excel builders remain separate
  implementations. Formula and value drift is controlled through regression
  and workbook-structure tests, but full calculated-value parity requires a
  spreadsheet calculation engine or a future shared formula specification.
- `contingency_pct` is an informational ACCERT-interface placeholder and does
  not currently affect capital cost or pricing.
- The modular numeric engine writes concise summary workbooks. Excel mode
  remains a separate output path that preserves the detailed formula-driven
  layouts, DCF sheets, and charts.

### Fixed
- External FOM overrides now replace fixed O&M directly in the numeric
  Greenfield and C2N pricing paths, including explicit zero values.
- FOM, VOM, fuel, and GCC overrides are now consumed by all formula-driven
  scenario workbooks.
- Phased PTC decomposition now uses the same discounted cash flows as the
  phased headline prices, including the Mode 4 blend.
- Legacy workbook builders now use the canonical MACRS schedules.
- Legacy reliability formulas clamp active nuclear units to zero.
- `apex combine` now generates the full combined workbook.
- Corrected reliability documentation rendering and workbook-sheet names.
- Corrected Greenfield, C2N, and Uprate DCF unit matrices to occupy Excel
  rows 29–78 consistently.
- Dedicated Uprate DCF sheets now use their strategy-specific OCC category.
- Combined-workbook formulas and chart ranges are rewritten to the prefixed
  scenario sheet names.
- External OCC overrides remain first-unit/BOAK values while configured
  learning and multi-unit savings remain active.

### Documentation and API consistency (audit follow-up)
- **Manual (`docs/manual/APEX_manual_ANL.tex`):**
  - Revised Mode 2 residual value now shows the implemented configurable rule
    `RV(τ) = TCI_all × RV%` instead of the inverted CRF ratio, and points to the
    theoretical annuity benchmark for the distinction.
  - DCF construction-finance equations now derive both the OCC-base and CFC rows
    from a single `raw_OCC` intermediate so they partition the financed capital
    exactly (`OCC = raw/CFF`, `CFC = raw·(1−1/CFF)`), matching the legacy Excel
    generators; noted that the Python DCF collapses this into one `raw_occ`
    series.
  - C2N FOM premium in the comparison table corrected from ×1.25 to ×1.10
    (matches `C2N_BROWNFIELD_PREMIUM = 1.1`).
  - Unplanned-outage comparison row now reflects the implementation: Greenfield
    2% default, C2N 0% default, Uprate 2% default (all explicit).
  - Revised Mode 3 data-center consumption uses `P_DC,peak` (not `P_total`), and
    Mode 3 wording/labels use the signed `E_settle = E_nuclear − E_DC` settlement.
  - Standardized "100-column annual DCF timeline, 60-year operating life per unit".
  - C2N modifications renumbered 1–5 (were 2–6); "all six" → "all five".
  - Uprate GCC stated as base $100/kWe (USD2022) × 1.1 = $110/kWe (USD2025).
  - Reliability appendix rewritten to document both the primary
    (whole-reactor-deficit-quantized, five-branch backup) and secondary
    (full demand-state enumeration) models, matching
    `src/apex/reliability/calculator.py`.
- **Code/docs:**
  - `apex.combine()` / `reporting.combine_workbooks()` no longer take an ignored
    `projects` argument; signature is now `combine(out_path)` and documents that
    it always emits the Greenfield + C2N + Uprate workbook.
  - Mode 3 DCF row-85 label changed from "PPA Export Rev M3 (Positive)" to
    "PPA Export/Backup Settle M3 (Signed $)" in all three legacy generators.
  - `CONTRIBUTING.md` FormulaSpec guidance softened to reflect current state
    (most `core/` functions return numbers; FormulaSpec is a long-term goal).
  - README "pure-Python" wording clarified (NumPy/pandas ship binary wheels).
  - Greenfield parity test docstring corrected: ITC forces §48E → 5-yr MACRS
    (was stale "§45U → 15-yr MACRS").

### Mode 3 full-underwrite accounting (model change)
- **Standard and phased Mode 3** now bill VOM/fuel on nuclear generation and
  credit the full plant PTC: `P_M3 = (F + (VOM - PTC) * E_N - R_settle) / E_DC`.
  Previously VOM and PTC were applied per DC MWh, which omitted the variable
  cost of exported MWh (overstating the export credit) and charged nuclear VOM
  on grid-supplied shortfall MWh. Surplus is now credited at the merchant margin
  `p_grid - VOM`.
- Python: `core.lcoe.mode3_shared_risk_std` takes nuclear generation and returns
  the full-underwrite price; `core.dcf.phased_modes` retains a `ppa_plant_gen`
  array and puts `+VOM * NPV(ppa_plant_gen)` in the Mode 3 numerator, removing
  the trailing VOM adder. Callers in `scenarios/_engine.py` and
  `scenarios/uprate.py` updated.
- Excel (Greenfield, C2N, Uprate incl. all five Uprate DCF sheets): standard
  Mode 3 and Mode 3 $/MWh-IT cells scale VOM-PTC by `E_N / E_DC`; DCF B13 adds
  `+VOM*NPV(row 82)` and drops the trailing VOM adder; cost decomposition
  updated so standard and phased Mode 3 rows still sum to the price.
- Reference values: canonical Greenfield Mode 3 standard 71.93 -> 71.81, phased
  71.61 -> 71.49; legacy-config phased Mode 3 74.36 -> 74.24 (intentional
  departure from the legacy workbook; Modes 1, 2, 4 unchanged).
- Excel relabels (no numeric change): DCF row 16 and B6 now read "CFF Share of
  Capital - legacy split, not IDC"; decomposition column "Const. Finance (std)
  / CFF Share (phased)".
- Manual: Mode 3 equations (standard, lease-equivalent, DCF, Uprate DCF),
  surplus/shortfall interpretation, full-underwrite allocation policy; Mode 2
  hybrid documented as an open policy item and phased Mode 2 PTC shown as
  implemented; phased construction-financing behaviour; ATB-correspondence and
  validation claims toned down.
- Tests: Mode 3 surplus/shortfall/load-matched identities, PTC and VOM
  scaling, and Excel B13 structure checks for all three builders.

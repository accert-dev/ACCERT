# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/en/1.0.0/)
and this project adheres to [Semantic Versioning](http://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- APEX (Argonne Power Purchase Agreement Explorer) as the `apex` package in `src/apex`, with its LaTeX technical manual in `src/apex/doc`, tests in `test/apex`, and example inputs in `tutorial/apex`. Earlier APEX history is in `src/apex/CHANGELOG.md`.
- ACCERT to APEX bridge (`apex.integration.accert`, `accert-apex` command) that passes the ACCERT total OCC to APEX as an external OCC override, with an AP1000 example.
- `apex` and `apex-reliability` commands.
- APEX installation, input, usage, reliability, and coupling pages in the User's Guide.
- APEX battery storage price adder (`StorageInputs`, off by default) and APEX uncertainty and sensitivity tools (`apex uq`, `apex sensitivity`, `apex uprate-uq`, `apex uprate-sensitivity`, `apex.analysis`), with User's Guide pages (APEX 0.1.1).
- APEX technical manual updated for the December 2026 OSTI release (APEX 0.1.1): Python implementation only, with a new uncertainty and sensitivity section.

### Changed
- `xlsxwriter` added and `openpyxl` raised to 3.1.5 in the dependencies.

## [2.1.0] - 2026-11-05

### Added
- Six NREL Annual Technology Baseline Code of Account scenarios for large reactors and SMRs.
- Editable per-run IAT adjustment factors and country support for Thailand, Vietnam, and Indonesia.
- Validated scenario caching and managed local GUI startup, reuse, health reporting, and shutdown.

### Changed
- Redesigned the IAT/CRT GUI with clearer workflow navigation, preflight validation, result summaries, charts, tables, and responsive behavior.
- Synchronized reactor settings across IAT and CRT and expanded CRT sensitivity and workflow validation coverage.
- Updated installation and GUI documentation for Python 3.10 and newer.

### Fixed
- Preserved the United States IAT baseline and corrected country-comparison behavior.
- Corrected zero-ITC handling, CRT input constraints, capital-cost charts, dashboard exports, and local GUI lifecycle behavior.

## [2.0.0] - 2026-09-14

### Added
- **Stellarator model** for fusion cost estimation, adding stellarator-specific algorithms, variables, and LCOE evaluation. ([#47](https://github.com/accert-dev/ACCERT/pull/47))
- **Example:** new tutorial `docs/source/example/stellarator.rst` showing input structure and run steps. ([#47](https://github.com/accert-dev/ACCERT/pull/47))
- SQLite-backed ACCERT database workflow and CSV result generation.
- CRT and IAT workflow APIs, examples, GUI integration, and regression tests.
- Expanded NEcost tutorial examples and validation/report-check inputs.
- GitHub Actions CI workflow for automated tests and package checks.
- Built-in ACCERT SON parser fallback for command-line Python runs without NEAMS Workbench.
- GUI walkthrough GIFs for IAT-only and connected IAT-to-CRT workflows.

### Changed
 - **Fusion examples** now distinguish the large tokamak tutorial from the Stellarator and Mirror tutorials.
 - The large tokamak tutorial now uses ``ref_model = "large_tokamak"`` instead of the generic ``fusion`` selector; ``fusion`` remains supported as a backward-compatible alias.

 - **Fusion output naming** standardized across reactor types. ([#47](https://github.com/accert-dev/ACCERT/pull/47))

 - **Database variable entries** updated for consistency and unit handling. ([#47](https://github.com/accert-dev/ACCERT/pull/47))
- Reorganized Workbench templates into ACCERT, NEcost, and common template namespaces.
- Renamed CRF workflow references to CRT.
- ACCERT post-process OCC summaries now use generic ``value_escalated_*``
  column names tied to the configured target dollar year.

### Fixed
- Minor aggregation errors in fusion LCOE calculations. ([#47](https://github.com/accert-dev/ACCERT/pull/47))
- Variable quotation issue for reading the input.([#47](https://github.com/accert-dev/ACCERT/pull/47))
- Windows test import paths and refreshed integration gold outputs.

### Removed
- Legacy MySQL workflow/test pieces.
- Old generated documentation and obsolete template locations.

## [1.0.0]

### Fixed
- Address #30 #16 #22
 **Table and Column Cleanup**:
   - Removed redundant tables, including the `variable links` table, which was previously used across all models.
   - Removed the following columns from the `account` table:
     - `lft`
     - `rgt`
     - `cost elements`
     - `main subaccounts`
     - `unit`
     - `cost_2011`
     - `cost_1987`
   - These changes streamline the database structure, removing unnecessary complexity.

 **Database Procedure Usage**:
   - Consolidated database interactions through named database procedures for consistency and maintainability.
   - Removed redundant database procedures to streamline operations and eliminate outdated or unnecessary functionality.
### Added 
 **Fusion Model Addition**: 
   - A new fusion model has been integrated into ACCERT to extend its functionality and coverage for fusion-related cost assessments.

 **Refactor of Algorithm Handling**:
   - All fusion-related functions have been migrated from the `algorithm` table in the database to a dedicated Python file, improving maintainability and separating model logic from the database structure.

 **Print and Result Handling**:
   - Updated the print messages for better clarity during the execution of different models.
   - Refactored the method for handling results to accommodate the specific needs of various models.

 **Account Table Acceptance**:
   - ACCERT now supports account tables that do not include split categories for cost elements, enhancing its flexibility for different input formats, this feature is needed for the Fusion model.

**Reference Table Updates**:
   
 - All reference tables have been updated to reflect the structural changes and new functionality.

**Workbench Template update**
- All templates have been updated and tested in Workbench.
   

## [0.1.0]

### Added

* ACCERT relational database
* PWR-12BE case
* ABR1000 case
* initial documentation

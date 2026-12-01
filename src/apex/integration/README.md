# apex.integration - ACCERT coupling

This package holds the hooks that let **ACCERT** (capital-cost estimator) drive
**APEX** (pricing). It is intentionally small today and will grow as the coupling
is built out.

## What belongs here

- `accert.py` - the `ExternalOverrides` bridge. ACCERT values enter through `ExternalOverrides`.
  External OCC replaces only the internal first-unit/BOAK estimate; configured learning and multi-unit
  savings remain active for later units. External FOM, VOM, fuel, and GCC
  replace their corresponding effective cost components. The numeric engine in
  `apex.core` already honors these overrides directly.

## Current state

- **Data coupling works now.** Build `ExternalOverrides(occ=(True, <USD2025 $/kWe>))`
  and pass it on `ScenarioInput`; call `apex.compute_lcoe(inp)`.
- Dollar-year rule: ACCERT OCC is already USD2025 - do **not** re-escalate it.

## ACCERT side

The bridge that reads an ACCERT post-process CSV and fills in
`overrides.occ` lives in ACCERT at `src/apex_bridge.py`. Usage is described in
the ACCERT docs, `docs/source/user/apex/accert_coupling.rst`.

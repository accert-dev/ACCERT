# apex.io - input / output contract

This package defines the **stable surface** callers use to describe a scenario and
read results. Treat it like a public API.

## What belongs here

- `inputs.py` - `ScenarioInput` and its parts (`TechnicalInputs`, `FinancialInputs`,
  `TaxCreditInputs`, `ExternalOverrides`), plus the reliability tool's
  `ReliabilityInputs`. All frozen dataclasses with documented defaults and units.
- `results.py` - `ModeResults` (the four pricing modes, standard + phased) and
  `ScenarioResult` (modes + key intermediates + optional xlsx path).

## Stability rule

`ScenarioInput` is the contract ACCERT and user scripts build against. **Add new
optional fields freely; do not rename or remove existing ones** without bumping the
major version in `apex/version.py`. A rename here breaks every caller (including
ACCERT), so it must be deliberate.

## Where to extend

- New scenario knob → add a field to the relevant dataclass with a sensible default
  and a one-line comment giving its units and manual section.
- New output → add a field to `ScenarioResult` (defaulted), so older callers keep
  working.

The full field reference is in the ACCERT docs, `docs/source/user/apex/input.rst`.

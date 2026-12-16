"""Uncertainty (Monte Carlo) and sensitivity tools built on the APEX engine.

Command line::

    apex uq --input my_scenario.json --scenarios greenfield --json-out uq.json
    apex sensitivity --input my_scenario.json --scenarios greenfield
    apex uprate-uq
    apex uprate-sensitivity

Python::

    from apex.io.config import load_scenario
    from apex.analysis import run_uq, run_sensitivity

    inp = load_scenario("my_scenario.json", scenario="greenfield")
    uq = run_uq(inp, "greenfield", n=2000, seed=1)
    uq["deterministic"]                              # $/MWh per mode
    uq["case_stats"]["Accumulated"]["mode1"]["P50"]

    sens = run_sensitivity(inp, "greenfield")
    sens["base_prices"], sens["tornado"]["mode1"]

Storage follows the scenario: a scenario with ``storage.enabled`` includes the
battery adder in every result.
"""

from __future__ import annotations

__all__ = ["run_uq", "run_sensitivity"]


def run_uq(inp=None, scenario: str = "greenfield", *, n: int = 10_000,
           seed: int = 12345, out_path: str | None = None) -> dict:
    """Monte Carlo uncertainty for one Greenfield or C2N scenario.

    `inp` is the scenario (a ScenarioInput, e.g. from ``load_scenario``); the
    scenario defaults are used when it is None. Returns the result dict with
    ``deterministic`` (the plain APEX prices), ``case_stats`` (P10/P50/Mean/
    P90/Std/Min/Max per case and mode) and ``cases`` (the sampled prices).
    Writes the results workbook too when `out_path` is given.
    """
    import numpy as np

    from apex.analysis import uq

    res = uq.run_scenario(scenario, n, np.random.default_rng(seed), base_input=inp)
    if out_path:
        uq.write_workbook([res], out_path, n, seed, uprate_note=False)
    return res


def run_sensitivity(inp=None, scenario: str = "greenfield", *, points: int = 9,
                    out_path: str | None = None) -> dict:
    """One-at-a-time sensitivity for one Greenfield or C2N scenario.

    `inp` is the scenario (a ScenarioInput); the scenario defaults are used when
    it is None. Returns the result dict with ``base_prices``, ``tornado`` (per
    mode, (parameter, low price, high price)) and ``sweeps``. Writes the
    results workbook too when `out_path` is given.
    """
    from apex.analysis import sensitivity

    res = sensitivity.run_scenario(scenario, points, base_input=inp)
    if out_path:
        sensitivity.write_workbook([res], out_path, points, uprate_note=False)
    return res

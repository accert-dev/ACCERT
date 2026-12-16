.. _apex_uncertainty:

Uncertainty and Sensitivity
===========================

``apex.analysis`` runs two studies on top of the APEX engine:

* **Uncertainty (UQ).** A Monte Carlo over five uncertain inputs gives a
  distribution of each of the four prices.
* **Sensitivity.** One input is swept at a time, and the result is a tornado
  chart per mode.

Both call the same engine as ``apex greenfield`` and ``apex c2n``, so a run
with nothing varied reproduces the plain APEX prices.

Uncertainty
-----------

Sampled inputs and default distributions:

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Input
     - Distribution
   * - First-unit OCC
     - Lognormal (median at the Moderate value)
   * - Total O&M
     - Lognormal (median at the Moderate value)
   * - Fuel
     - Beta-PERT
   * - Real WACC
     - Beta-PERT, 3.5 / 5.5 / 8.5 %
   * - Construction duration
     - discrete, about 5 to 10 years

The sampled OCC, O&M and fuel go in before APEX's learning, multi-unit
savings, construction financing, phasing and residual value. In the
single-input cases (OCC, O&M, Fuel, Duration, WACC), the other inputs are held
at the scenario's own values. The Accumulated case varies all five inputs
together, with rank correlations between OCC, duration and WACC.

The WACC distribution comes from the literature, not from the scenario. If
the scenario's own real WACC is lower (3.9 % for the Greenfield defaults), the
WACC and Accumulated cases sit above the deterministic price. The results
sheet says so.

Sensitivity
-----------

The sweeps are fuel cost (5 to 15 $/MWh), capacity factor (85 to 95 %), PPA
term (15 and 30 years), grid price (5 to 50 $/MWh, Mode 3 only), and, when
storage is on, the battery capital cost (0.5x to 1.5x). WACC is held at the
scenario value.

Running
-------

Command line, Greenfield and C2N:

.. code-block:: shell

   $ apex uq --input my_scenario.json --scenarios greenfield --n 10000 \
       --out uq.xlsx --json-out uq.json
   $ apex sensitivity --input my_scenario.json --scenarios greenfield \
       --out sens.xlsx --json-out sens.json

``--input`` is a normal APEX scenario file (see :ref:`apex_input`); fields it
leaves out take the scenario defaults. Without ``--input`` the run starts from
the defaults. The other flags apply on top of the file. ``--storage`` adds the
default battery if the scenario has none, and ``--no-storage`` removes it.
Each tool lists its options with ``--help``.

Uprate has its own tools, which use a scoped uprate model (one PWR unit, EPU,
100 MWe) and take flags only:

.. code-block:: shell

   $ apex uprate-uq --n 10000 --out uprate_uq.xlsx
   $ apex uprate-sensitivity --out uprate_sens.xlsx

From Python, Greenfield and C2N:

.. code-block:: python

   from apex.io.config import load_scenario
   from apex.analysis import run_uq, run_sensitivity

   inp = load_scenario("my_scenario.json", scenario="greenfield")
   uq = run_uq(inp, "greenfield", n=10000, seed=1)
   print(uq["deterministic"])                             # plain APEX prices
   print(uq["case_stats"]["Accumulated"]["mode1"]["P50"])

   sens = run_sensitivity(inp, "greenfield")
   print(sens["tornado"]["mode1"])                        # (input, low, high)

Results
-------

The workbook (``--out``) has an Inputs sheet and a Results sheet per scenario
for UQ, with P10, P50, mean, P90, standard deviation, min, max and the chance
of exceeding a target price, plus distribution charts. For sensitivity it has
the tornado charts and the sweep tables. ``--json-out`` writes the same
summary numbers as JSON.

Many flags carry cell names such as B67 in their help text. They come from
the APEX Excel dashboard, which stays in the GitLab APEX repository and calls
these same tools. Here they are ordinary inputs, and a JSON scenario covers
most of them.

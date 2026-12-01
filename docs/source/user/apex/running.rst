.. _apex_running:

Running APEX
============

APEX can be run from the command line or from Python; both use the same
numeric engine.

Scenarios
---------

.. list-table::
   :header-rows: 1
   :widths: 15 40 45

   * - Scenario
     - Use for
     - Python
   * - greenfield
     - a new nuclear plant
     - ``apex.run_greenfield(inp)``
   * - c2n
     - a coal plant retrofitted to nuclear (INL retrofit OCC, no GCC,
       1.1x brownfield O&M)
     - ``apex.run_c2n(inp)``
   * - uprate
     - added capacity at an existing plant, using the ``1U``, ``2U``,
       ``3U``, or ``All`` strategy
     - ``apex.run_uprate(inp)``

Command line
------------

.. code-block:: shell

   $ apex greenfield --input my_scenario.json --out greenfield.xlsx
   $ apex c2n --input my_scenario.json --out c2n.xlsx
   $ apex uprate --input my_uprate.json --out uprate.xlsx

Without ``--input`` the scenario defaults are used. ``--mwe`` and ``--units``
change the unit size and count:

.. code-block:: shell

   $ apex greenfield --mwe 300 --units 4 --out smr.xlsx

A first run, starting from the shipped example:

.. code-block:: shell

   $ cp tutorial/apex/scenario_example.json my_scenario.json
   $ apex greenfield --input my_scenario.json --out first_run.xlsx

Python
------

.. code-block:: python

   import apex
   from apex.io.config import load_scenario
   from apex.io.inputs import ScenarioInput, TechnicalInputs, TaxCreditInputs

   # from a JSON file, using the greenfield defaults for anything not set
   inp = load_scenario("my_scenario.json", scenario="greenfield")
   result = apex.run_greenfield(inp)
   print(result.modes.mode1_lcoe_std)

   # or built directly
   inp = ScenarioInput(
       technical=TechnicalInputs(unit_capacity_mwe=1000.0, n_units=1, ppa_duration_yr=30),
       tax=TaxCreditInputs(credit_type="ITC", itc_pct=0.30),
   )
   modes = apex.compute_lcoe(inp, scenario="greenfield")

``run_*`` returns a ``ScenarioResult``. If ``out_path`` (or ``--out``) is
given it also writes a one-sheet summary workbook with the resolved inputs,
the capital and plant metrics, and the prices. ``compute_lcoe`` returns only
the prices and never writes a file.

Results
-------

APEX reports four prices in $/MWh, each in a standard and a phased form:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Field
     - Meaning
   * - ``mode1_lcoe_*``
     - LCOE over the 60-year life
   * - ``mode2_ppa_*``
     - Two-part PPA over the contract term, with residual value credited
   * - ``mode3_ppa_*``
     - Full underwrite: the data center carries the whole-plant fixed cost,
       all plant VOM and fuel, and the full PTC on nuclear generation, plus
       a wholesale settlement (export revenue when generation exceeds demand,
       grid backup cost when it falls short), and pays per MWh consumed
   * - ``mode4_ppa_*``
     - Mankala PPA: an at-cost price for the data-center share blended with
       a market LCOE for the utility share

The standard form uses an all-at-once annuity. The phased form uses the
annual DCF with staggered commissioning (60-year operating life per unit).

``ScenarioResult`` also carries ``occ_1st_unit_per_kwe``,
``effective_avg_occ_per_kwe``, ``tci_all_at_once_per_kwe``,
``capacity_factor``, ``total_cap_mwe``, ``gcc_per_kwe``, ``notes``, and
``xlsx_path``. For uprate, ``total_cap_mwe`` is the added capacity only.

.. note::

   The parity tests in ``test/apex/integration`` lock the engine to values
   from the original APEX spreadsheets. That is regression protection, not
   an independent check of the ATB equations.

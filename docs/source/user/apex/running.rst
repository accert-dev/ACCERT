.. _apex_running:

Running APEX
============

APEX can be run from the command line, from Python, or used to write the full
spreadsheet model. The command line and Python calls use the same numeric
engine. The formula-driven workbooks are a separate code path kept in step
with it by regression tests.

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

   $ cp src/APEX/tutorial/scenario_example.json my_scenario.json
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

``run_*`` returns a ``ScenarioResult`` and writes a summary workbook if
``out_path`` is given. ``compute_lcoe`` returns only the prices and never
writes a file.

Spreadsheet model
-----------------

To get the original spreadsheet tools with live formulas, DCF sheets, and
charts:

.. code-block:: shell

   $ apex excel --out APEX_Combined.xlsx

This writes greenfield, C2N, and uprate in one workbook with a shared input
sheet. Single-scenario workbooks are available from Python:

.. code-block:: python

   from apex import excel
   excel.build_greenfield_workbook("Greenfield.xlsx")
   excel.build_c2n_workbook("C2N.xlsx")
   excel.build_uprate_workbook("Uprate.xlsx")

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

.. list-table:: Workbook contents
   :header-rows: 1
   :widths: 45 55

   * - Builder
     - Sheets
   * - ``build_greenfield_workbook``, ``build_c2n_workbook``
     - interface, PPA Calculator, Cash Flow DCF
   * - ``build_uprate_workbook``
     - the above plus DCF_1U, DCF_2U, DCF_3U, DCF_All
   * - ``build_combined_workbook`` (``apex excel``)
     - all three scenarios with one shared interface sheet

The PPA Calculator sheet holds the resolved inputs and the headline prices.
The Cash Flow DCF sheet holds the year-by-year levelization.

.. note::

   The tests check workbook structure and formula text with ``openpyxl``,
   which does not evaluate formulas. Agreement with the legacy workbooks is
   regression protection, not an independent check of the ATB equations.

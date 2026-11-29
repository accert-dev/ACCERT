.. _apex_coupling:

ACCERT to APEX
==============

``src/apex_bridge.py`` takes the OCC that ACCERT calculates and uses it as
the capital cost in an APEX scenario. It works the same way as the NEcost
``accert_coupling`` block: ACCERT writes its post-process CSV, and the bridge
reads ``total_OCC`` from the ``value_escalated_dollar_per_kw`` column.

What gets passed
----------------

The bridge sets ``overrides.occ = [true, <ACCERT total_OCC>]`` and
``overrides.source_label = "ACCERT"`` in the APEX input. Everything else in
the APEX scenario is left as you wrote it, including other overrides.

* **Units.** ACCERT reports $/kWe using the ``power(Electric)`` value in its
  input. Without an Electric power entry there is no $/kWe value and the
  bridge stops with an error.
* **Dollar year.** APEX treats an external OCC as USD2025 and does not
  escalate it. The bridge checks ``escalated_dollar_year`` in the CSV and
  refuses anything other than 2025. 2025 is the ACCERT default target year.
* **First unit.** APEX treats the external OCC as the first-unit (BOAK)
  cost and still applies learning and multi-unit savings to later units. If
  the ACCERT model already prices the whole multi-unit site (the AP1000
  example covers two units), set ``"apply_multi_unit_saving": false`` in
  the APEX scenario so the saving is not counted twice.

Only OCC is passed for now. APEX also accepts FOM, VOM, fuel, and GCC
overrides (see :ref:`apex_input`); they can be added to the bridge once
ACCERT reports them.

Preparing the ACCERT input
--------------------------

The ACCERT input needs the OCC post-process block and an electric power:

.. code-block:: son

   accert {
       ref_model = "AP1000"
       post_process { occ = true }
       power(Thermal){ value = 6800 unit = MW }
       power(Electric){ value = 2234 unit = MW }
       ...
   }

``tutorial/accert/AP1000.son`` already has both.

Preparing the APEX scenario
---------------------------

Write the APEX scenario as usual (see :ref:`apex_input`), leaving out the OCC.
The unit size and count should describe the same plant ACCERT costed.
``tutorial/apex/AP1000.apex.json`` is set up for the two-unit AP1000 example:
two 1117 MWe units, a 2234 MWe data-center load, and multi-unit savings
turned off.

Running
-------

Run ACCERT first, then APEX:

.. code-block:: shell

   $ python src/apex_bridge.py -i tutorial/accert/AP1000.son \
       --scenario tutorial/apex/AP1000.apex.json \
       -o apex_input.json --run greenfield

Or start from a post-process CSV you already have. This does not need
Workbench:

.. code-block:: shell

   $ python src/apex_bridge.py --post-csv AP1000_post_20261110_101500.csv \
       --scenario tutorial/apex/AP1000.apex.json \
       -o apex_input.json --run greenfield --xlsx AP1000_APEX.xlsx

Without ``--run`` the bridge only writes ``apex_input.json``, which can then
go to the APEX command line:

.. code-block:: shell

   $ apex greenfield --input apex_input.json --out AP1000_APEX.xlsx

.. list-table:: Options
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Meaning
   * - ``-i``, ``--accert-input``
     - ACCERT SON input. ACCERT is run first, in the output folder.
   * - ``--post-csv``
     - existing ``*_post_*.csv`` file (instead of ``-i``)
   * - ``--scenario``
     - APEX scenario JSON to start from
   * - ``--metric``
     - post-process metric to use, default ``total_OCC``
   * - ``-o``, ``--output``
     - APEX input file to write, default ``apex_input.json``
   * - ``--run``
     - ``greenfield``, ``c2n``, or ``uprate``: also run APEX and print the
       prices
   * - ``--xlsx``
     - APEX results workbook, used with ``--run``

The tutorial driver does the same in a script:

.. code-block:: shell

   $ python tutorial/apex/accert_apex_workflow.py
   $ python tutorial/apex/accert_apex_workflow.py AP1000_post_20261110_101500.csv

From Python
-----------

.. code-block:: python

   from apex_bridge import build_apex_input, run_apex

   data = build_apex_input("AP1000_post_20261110_101500.csv",
                           scenario="tutorial/apex/AP1000.apex.json")
   result = run_apex(data, "greenfield")
   print(result.occ_1st_unit_per_kwe, result.modes.mode1_lcoe_std)

``read_accert_occ`` and ``accert_overrides`` are also available for when you
build the APEX ``ScenarioInput`` yourself.

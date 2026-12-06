.. _apex_coupling:

ACCERT to APEX
==============

The ``accert-apex`` command (module ``apex.integration.accert``) takes the
OCC that ACCERT calculates and uses it as the capital cost in an APEX
scenario. It works the same way as the NEcost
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
  escalate it. The bridge reads ``escalated_dollar_year`` from the CSV and
  refuses anything other than 2025, which is the ACCERT default target year.
  The APEX scenario must also be in ``USD2025``.
* **First unit.** APEX treats the external OCC as the first-unit (BOAK)
  cost. Later units are still reduced by multi-unit savings and, with phased
  construction, by batch learning. If the ACCERT model already prices the
  whole multi-unit site (the AP1000 example covers two units), set
  ``"apply_multi_unit_saving": false`` and ``"phasing_strategy": "All at
  once"`` so the reduction is not counted twice. If ACCERT costed a single
  unit, leave them on.

Only OCC is passed for now. APEX also accepts FOM, VOM, fuel, and GCC
overrides (see :ref:`apex_input`); they can be added to the bridge once
ACCERT reports them.

Checks
------

Before writing the APEX input the bridge runs APEX once on it. It stops with
an error when:

* the CSV is not a current ACCERT post-process file, the metric is missing,
  or there is no $/kWe value or dollar year;
* the ACCERT OCC is not in 2025 dollars, or the APEX scenario is not
  ``USD2025``;
* APEX's first-unit OCC does not come out equal to the ACCERT value.

It also stops by default when:

* ACCERT costed the whole site and APEX lowers the average OCC below the
  ACCERT value (the message gives both numbers);
* the ACCERT plant size matches neither the APEX unit size nor the site
  total;
* the APEX scenario is ``uprate``, where the OCC applies to the added
  capacity only.

These conditions materially change the economic basis. If the combination is
intentional, ``--allow-cost-basis-mismatch`` acknowledges it, prints a
``WARNING`` line, and allows the bridge to write the input.

A ``NOTE`` line is printed if the APEX scenario already had an OCC override
that the ACCERT value replaces.

Preparing the ACCERT input
--------------------------

The ACCERT input needs the OCC post-process block and an electric power:

.. code-block:: son

   accert {
       ref_model = "AP1000"
       target_dollar_year = 2025
       post_process { occ = true }
       power(Thermal){ value = 6800 unit = MW }
       power(Electric){ value = 2234 unit = MW }
       ...
   }

``tutorial/accert/AP1000.son`` already has these.

Preparing the APEX scenario
---------------------------

Write the APEX scenario as usual (see :ref:`apex_input`), leaving out the OCC.
The unit size and count should describe the same plant ACCERT costed.
``tutorial/apex/AP1000.apex.json`` is set up for the two-unit AP1000 example:
two 1117 MWe units built at once, a 2234 MWe data-center load, and multi-unit
savings turned off.

Running
-------

``accert-apex`` is installed by ``python -m pip install -e .`` (see
:ref:`apex_install`); ``python -m apex.integration.accert`` with ``src`` on the
path does the same. Run ACCERT first, then APEX:

.. code-block:: shell

   $ accert-apex -i tutorial/accert/AP1000.son \
       --scenario tutorial/apex/AP1000.apex.json \
       -o apex_input.json --run

The ``-i`` option preserves ACCERT's normal NEAMS Workbench invocation by
running ``src/Main.py -i <input>``. It therefore uses the source checkout,
just like the Workbench build. Without ``sonvalidxml``, ACCERT reads the SON
input with its own parser. With a plain wheel install, run ACCERT first and
use ``--post-csv``. To start from a post-process CSV you already have:

.. code-block:: shell

   $ accert-apex --post-csv AP1000_post_20261110_101500.csv \
       --scenario tutorial/apex/AP1000.apex.json \
       -o apex_input.json --run --xlsx AP1000_APEX.xlsx

For the AP1000 example this gives a total OCC of about 7,395 $/kWe and a
Mode 1 LCOE of about 65 $/MWh.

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
   * - ``--type``
     - ``greenfield`` (default), ``c2n``, or ``uprate``. Selects the APEX
       defaults for fields the scenario leaves out.
   * - ``--metric``
     - post-process metric to use, default ``total_OCC``
   * - ``-o``, ``--output``
     - APEX input file to write, default ``apex_input.json``
   * - ``--run``
     - also run APEX and print the OCC and prices
   * - ``--xlsx``
     - APEX results workbook, used with ``--run``
   * - ``--allow-cost-basis-mismatch``
     - continue only after explicitly accepting a capacity or OCC-basis
       mismatch

The tutorial driver does the same in a script:

.. code-block:: shell

   $ python tutorial/apex/accert_apex_workflow.py
   $ python tutorial/apex/accert_apex_workflow.py AP1000_post_20261110_101500.csv

From Python
-----------

.. code-block:: python

   from apex.integration.accert import build_apex_input, check_scenario, read_accert_occ, run_apex

   post_csv = "AP1000_post_20261110_101500.csv"
   data = build_apex_input(post_csv, scenario="tutorial/apex/AP1000.apex.json")
   for message in check_scenario(data, "greenfield", read_accert_occ(post_csv)["electric_mw"]):
       print("WARNING:", message)
   result = run_apex(data, "greenfield")
   print(result.occ_1st_unit_per_kwe, result.modes.mode1_lcoe_std)

``accert_overrides`` returns just the ``overrides`` entries, for when you
build the APEX ``ScenarioInput`` yourself.

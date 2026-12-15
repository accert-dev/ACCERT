.. _apex_storage:

Battery Storage Adder
=====================

APEX can add the cost of a battery (BESS) built next to the plant to every
pricing mode. It is off by default, so results are unchanged until you turn
it on. When it is on, a $/MWh adder is added to the standard and the phased
price of each mode.

What it covers
--------------

The battery is sized as a fraction of the installed capacity (of the uprated
capacity for uprate), 4 hours by default. Its overnight cost, grid connection,
construction financing, 5-year MACRS with the storage ITC, fixed O&M and a
replacement every battery life are levelized over each mode's horizon and
energy:

* Mode 1 over plant generation and the project life,
* Modes 2 and 3 over contracted and data-center energy and the PPA term,
* Mode 4 as the Mankala blend of a base adder and the Mode 1 adder.

A battery with life left at the end of a horizon is credited at its
capital-recovery value, so any PPA term works (for example 20 years with a
15-year battery). The battery is a cost only: dispatch, arbitrage revenue,
round-trip losses and any effect on capacity factor or reliability are not
modeled. It is built at the start of the project, so the standard and phased
prices get the same adder. The equations are in Section 8 of the technical
manual.

Turning it on
-------------

JSON scenario (fields in :ref:`apex_input`):

.. code-block:: json

   "storage": {"enabled": true, "bess_power_frac_of_peak": 0.2, "bess_duration_hr": 4}

Command line. ``--bess`` turns it on with the defaults; any ``--bess-*``
option sets one input and also turns it on, including on top of an
``--input`` file:

.. code-block:: shell

   $ apex greenfield --bess
   $ apex greenfield --input my_scenario.json --bess-duration 6

The options are ``--bess-power-frac``, ``--bess-duration``,
``--bess-energy-cost``, ``--bess-power-cost``, ``--bess-grid-conn``,
``--bess-fom-frac``, ``--bess-life`` and ``--bess-itc``.

Python:

.. code-block:: python

   from dataclasses import replace
   import apex
   from apex.io.inputs import ScenarioInput, StorageInputs

   inp = replace(ScenarioInput.greenfield_defaults(), storage=StorageInputs(enabled=True))
   print(apex.compute_lcoe(inp, "greenfield").mode1_lcoe_std)

With the canonical defaults the adder is about 4.8 $/MWh for Greenfield and
Uprate and 4.7 $/MWh for C2N.

.. _apex_reliability:

Supply Reliability
==================

The reliability tool is independent of APEX pricing. It estimates the
probability that nuclear, grid import, and diesel capacity together meet the
facility demand, month by month over the project, and recommends a fleet size.

These three commands are the same program:

.. code-block:: shell

   $ apex reliability ...
   $ apex-reliability ...
   $ python -m apex.reliability ...

Inputs
------

Inputs can come from a JSON file or from command-line flags. The examples
``src/APEX/tutorial/reliability_example.json`` (Primary) and
``reliability_example_secondary.json`` (Secondary) contain every field.

.. list-table::
   :header-rows: 1
   :widths: 35 40 25

   * - Input
     - JSON field
     - Example
   * - Target reliability
     - ``target_reliability``
     - 0.999820
   * - Grid reliability
     - ``grid_reliability``
     - 0.999985
   * - Peak demand (MW)
     - ``peak_demand_mw``
     - 1000
   * - Reactor size (MW)
     - ``reactor_size_mw``
     - 300
   * - Refueling cycle (months)
     - ``refueling_cycle_months``
     - 18
   * - Refueling duration (months)
     - ``refueling_duration_months``
     - 1
   * - Nuclear forced outage rate
     - ``nuc_forced_outage_rate``
     - 0.02
   * - Grid import capacity (MW)
     - ``grid_import_capacity_mw``
     - 100
   * - Diesel capacity (MW)
     - ``diesel_total_capacity_mw``
     - 100
   * - Diesel fail to start
     - ``diesel_fail_to_start``
     - 0.01
   * - Diesel forced outage rate
     - ``diesel_forced_outage_rate``
     - ``null`` or 0.01
   * - Project duration (years)
     - ``project_duration_years``
     - 20
   * - Commissioning interval (months)
     - ``commissioning_interval_months``
     - 1
   * - First nuclear start year
     - ``first_nuclear_start_year``
     - 1
   * - Starting nuclear batch
     - ``starting_nuclear_batch``
     - 1
   * - Nuclear role
     - ``nuclear_role``
     - ``Primary``

Nuclear role
------------

**Primary.** Nuclear is sized for the whole facility, and grid and diesel
cover nuclear outages. Diesel is a standby source, so its reliability comes
from ``diesel_fail_to_start``.

.. math::

   N_{\text{base}} = \max\left(1, \left\lceil D/S \right\rceil\right)

For :math:`k` units in forced outage and :math:`N_a` units available after
refueling, the shortfall is
:math:`d_k = \max\left(0, N_{\text{base}} - (N_a - k)\right) S`, and grid
and diesel are checked against it.

**Secondary.** Nuclear covers what is left after grid and diesel. Diesel may
run continuously, so ``diesel_forced_outage_rate`` is used when given, with
``diesel_fail_to_start`` as the fallback.

.. math::

   N_{\text{base}} = \left\lceil \max(0, D - G - B) / S \right\rceil

A state fails when :math:`(N_a - k) S + I_g G + I_d B < D`, where
:math:`I_g` and :math:`I_d` are 1 when grid and diesel are available. Every
nuclear outage count is enumerated together with the four grid and diesel
combinations. The base fleet can be zero if grid and diesel already cover
the demand.

Here :math:`D` is peak demand, :math:`S` reactor size, :math:`G` grid import
capacity, and :math:`B` diesel capacity.

Monthly profile and recommendation
----------------------------------

For each month the tool counts the commissioned units, removes those in
refueling, applies the forced outage distribution to the rest, and evaluates
reliability for the chosen role. Months before the first unit starts are
assessed on grid and diesel alone.

Candidate fleets run from Reserve 0 to ``--max-reserves``. The
recommendation is the first one that meets ``target_reliability``.
``--recommendation-basis`` controls how each candidate is assessed:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Basis
     - Assessment
   * - ``all_online``
     - every installed unit is running
   * - ``legacy_mature``
     - default; the legacy Table 1 policy, including its use of refueling
       duration as a unit count
   * - ``strict_refueling``
     - ``ceil(total_units * refueling_duration / refueling_cycle)`` units
       offline
   * - ``worst_month``
     - lowest reliability over the commissioning and refueling profile

``--total-units`` picks a specific fleet for the printed summary and the
monthly profile.

Examples
--------

.. code-block:: shell

   # from a JSON file
   $ apex reliability --input src/APEX/tutorial/reliability_example.json --out Reliability.xlsx

   # Secondary role, worst-month basis, print summary only
   $ apex reliability \
       --input src/APEX/tutorial/reliability_example_secondary.json \
       --total-units 9 --max-reserves 8 \
       --recommendation-basis worst_month \
       --summary --no-workbook

   # all inputs as flags
   $ apex reliability \
       --nuclear-role Secondary --peak-demand-mw 1000 --reactor-size-mw 100 \
       --target-reliability 0.99982 --grid-reliability 0.999985 \
       --grid-import-capacity-mw 300 --diesel-total-capacity-mw 100 \
       --diesel-fail-to-start 0.01 --diesel-forced-outage-rate 0.01 \
       --nuc-forced-outage-rate 0.02 --project-duration-years 20 \
       --summary --out Reliability_secondary.xlsx

If a workbook is written and ``--out`` is not given, the file name includes
the APEX version.

From Python:

.. code-block:: python

   import apex
   from apex.reliability import ReliabilityInputs
   from apex.reliability.report import ReliabilityReportOptions

   inputs = ReliabilityInputs(
       nuclear_role="Secondary",
       peak_demand_mw=1000,
       reactor_size_mw=100,
       grid_import_capacity_mw=300,
       diesel_total_capacity_mw=100,
       diesel_forced_outage_rate=0.01,
   )
   options = ReliabilityReportOptions(max_reserves=5, recommendation_basis="worst_month")
   apex.run_reliability(inputs, out_path="Reliability.xlsx", options=options)

Calculation-only functions are in ``apex.reliability.calculator``.

Workbooks
---------

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * - Command or function
     - Calculation
     - Sheets
   * - ``apex reliability``, ``apex.run_reliability``
     - Python
     - Summary, Monthly Profile
   * - ``apex reliability-excel``, ``apex.build_reliability_excel``
     - Excel formulas (legacy layout)
     - Summary, Availability_Profile

The two paths differ in a few places:

* Python enumerates every nuclear failure state; the legacy formula stops at
  15 failed units.
* Python Secondary can use ``diesel_forced_outage_rate``; the legacy workbook
  always uses fail-to-start.
* Python compares capacity with a small MW tolerance; the legacy workbook
  compares directly.
* Primary keeps whole-reactor deficit steps in both, for compatibility.

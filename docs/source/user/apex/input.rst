.. _apex_input:

Preparing APEX Input
====================

An APEX scenario is a JSON file. Every field has a default, so the file only
needs the values that differ from the base case. Field names and defaults
come from ``src/apex/io/inputs.py``, which is the reference if this
page and the code ever disagree.

A complete example is ``tutorial/apex/scenario_example.json``. A shorter
one:

.. code-block:: json

   {
     "technical": {"unit_capacity_mwe": 1000, "n_units": 6, "ppa_duration_yr": 30},
     "tax": {"credit_type": "ITC", "itc_pct": 0.30, "macrs_schedule": "auto"},
     "dollar_year": "USD2025",
     "construction_duration_years": 7,
     "phasing_strategy": "One by one",
     "occ_assumption": "Conservative",
     "om_projection": "Conservative",
     "residual_value_pct": 0.50
   }

When you run ``apex greenfield``, ``apex c2n``, or ``apex uprate`` with
``--input``, omitted fields fall back to that scenario's defaults
(``ScenarioInput.greenfield_defaults()`` and so on), not to the generic
``ScenarioInput()`` defaults listed below. For example, the greenfield
defaults are six 1000 MWe units built one by one with a 30% ITC, and the C2N
defaults are three 330 MWe units with a 40% ITC and no grid connection cost.

Inputs are checked when the scenario is built. A value out of range (for
example ``itc_pct`` above 1) or a choice that is not in the lists below stops
the run with a ``ValueError`` naming the field.

The manual section for each group is given in brackets.

Top-level fields
----------------

.. list-table::
   :header-rows: 1
   :widths: 30 18 52

   * - Field
     - Default
     - Units or values
   * - ``technical``
     - see below
     - reactor and plant data [§5.1]
   * - ``financial``
     - see below
     - financing assumptions, NREL method [§2.1]
   * - ``tax``
     - see below
     - tax credits and MACRS [§2.7]
   * - ``uprate``
     - see below
     - uprate-only assumptions [§10]
   * - ``dc_peak_load_mwe``
     - ``null``
     - MWe; ``null`` uses total installed capacity [§5.2]
   * - ``cop``
     - ``5.2``
     - data-center cooling coefficient of performance [§5.2]
   * - ``dollar_year``
     - ``"USD2025"``
     - ``"USD2022"`` or ``"USD2025"`` (1.1x escalation for 2025) [§3.1]
   * - ``gcc_dollar_per_kwe``
     - ``100.0``
     - grid connection cost, $/kWe, USD2022 base [§3]
   * - ``construction_duration_years``
     - ``7``
     - integer, 0 to 10 [§3.6]
   * - ``phasing_strategy``
     - ``"All at once"``
     - ``"All at once"``, ``"Two-phase"``, ``"Three-phase"``, ``"One by one"`` [§3.5]
   * - ``phasing_interval_months``
     - ``12``
     - months between phases [§3.5]
   * - ``apply_multi_unit_saving``
     - ``true``
     - multi-unit bulk savings on later units [§3.4]
   * - ``occ_assumption``
     - ``"Moderate"``
     - ``"Moderate"`` or ``"Conservative"`` [§3.2]
   * - ``om_projection``
     - ``"Moderate"``
     - ``"Advanced"``, ``"Moderate"``, ``"Conservative"`` [§4]
   * - ``residual_value_pct``
     - ``null``
     - fraction; ``null`` gives 0.66 for a 20-year PPA, otherwise 0.50 [§7]
   * - ``contracted_power_per_unit_mwe``
     - ``null``
     - MWe per unit for Modes 2 and 3; ``null`` splits the data-center peak [§6.2]
   * - ``grid_price_per_mwh``
     - ``35.0``
     - wholesale price used in Mode 3, $/MWh [§6.3]
   * - ``dc_cost_of_capital_real``
     - ``0.0``
     - real fraction, Mode 4 [§6.4]
   * - ``dc_ownership_share``
     - ``0.4``
     - data-center ownership fraction, Mode 4 [§6.4]
   * - ``overrides``
     - all off
     - external costs, e.g. from ACCERT (see below)
   * - ``storage``
     - off
     - optional battery storage adder (see below) [§8]

The uprate defaults set ``residual_value_pct`` to ``0.0``. Uprate capital is
added to an existing host plant, so no separate residual value is credited
unless you set one.

``technical``
-------------

.. list-table::
   :header-rows: 1
   :widths: 30 15 55

   * - Field
     - Default
     - Meaning
   * - ``unit_capacity_mwe``
     - ``1000.0``
     - electrical capacity of one unit
   * - ``n_units``
     - ``1``
     - number of units on the site
   * - ``refuel_cycle_months``
     - ``18``
     - refueling cycle length
   * - ``refuel_outage_months``
     - ``1``
     - refueling outage length
   * - ``unplanned_outage_frac``
     - ``0.02``
     - unplanned unavailability
   * - ``project_life_yr``
     - ``60``
     - economic life
   * - ``ppa_duration_yr``
     - ``30``
     - PPA term

``financial``
-------------

.. list-table::
   :header-rows: 1
   :widths: 30 15 55

   * - Field
     - Default
     - Meaning
   * - ``debt_share``
     - ``0.80``
     - debt fraction
   * - ``equity_share``
     - ``0.20``
     - equity fraction (debt + equity must equal 1)
   * - ``r_debt``
     - ``0.075``
     - nominal interest rate on debt
   * - ``r_equity``
     - ``0.10``
     - nominal return on equity
   * - ``equity_premium``
     - ``0.02``
     - extra equity return during construction
   * - ``tax_rate``
     - ``0.257``
     - combined federal and state tax rate
   * - ``inflation``
     - ``0.025``
     - inflation rate

``tax``
-------

.. list-table::
   :header-rows: 1
   :widths: 30 15 55

   * - Field
     - Default
     - Meaning
   * - ``credit_type``
     - ``"None"``
     - ``"None"``, ``"ITC"``, or ``"PTC"``
   * - ``itc_pct``
     - ``0.30``
     - ITC fraction
   * - ``ptc_section``
     - ``"45U"``
     - ``"45U"``, ``"45Y"``, or ``"48E"``
   * - ``ptc_dollar_per_mwh``
     - ``30.0``
     - PTC rate
   * - ``macrs_schedule``
     - ``"auto"``
     - ``"auto"``, ``"15-year"``, or ``"5-year"``

With ``"auto"`` the depreciation schedule follows the credit: §45U (existing
nuclear PTC) uses 15-year MACRS, while §45Y (new nuclear PTC) and §48E (new
nuclear ITC) use 5-year MACRS.

``uprate``
----------

Only read by the uprate scenario.

.. list-table::
   :header-rows: 1
   :widths: 30 15 55

   * - Field
     - Default
     - Meaning
   * - ``reactor_type``
     - ``"PWR"``
     - ``"PWR"`` or ``"BWR"``
   * - ``occ_source``
     - ``"Default"``
     - ``"Default"`` or ``"INL 2025"``
   * - ``report_strategy``
     - ``"1U"``
     - ``"1U"``, ``"2U"``, ``"3U"``, or ``"All"``
   * - ``fom_change``
     - ``"Unchanged"``
     - fixed O&M adjustment
   * - ``fuel_change``
     - ``"Unchanged"``
     - fuel cost adjustment
   * - ``learning_rate``
     - ``0.0``
     - batch learning fraction, 0 to <1

Uprate prices only the added capacity. The strategy sets how many units are
modified, the uprate fraction per unit, the MUR/SPU/EPU/EPU+ category, and
the OCC that goes with it.

``overrides``
-------------

Each override is a ``[enabled, value]`` pair. When enabled, APEX uses the
value in place of its own estimate. This is how ACCERT results enter APEX.

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Field
     - Units and behavior
   * - ``occ``
     - USD2025 $/kWe. Taken as the first-unit (BOAK) OCC and not escalated
       again. Learning and multi-unit savings still apply to later units.
   * - ``fom``
     - USD2025 $/kWe-yr. Replaces fixed O&M, including an explicit 0.
   * - ``vom``
     - USD2025 $/MWh
   * - ``fuel``
     - USD2025 $/MWh
   * - ``gcc``
     - USD2025 $/kWe
   * - ``contingency_pct``
     - stored for reference only; not applied
   * - ``source_label``
     - text label for where the values came from, default ``"ACCERT"``

.. code-block:: json

   "overrides": {
     "occ": [true, 7650.0],
     "fom": [true, 150.0],
     "source_label": "ACCERT AP1000"
   }

When ``fom`` is overridden, APEX back-calculates its estimated total O&M as

.. math::

   \text{O\&M}_{\text{total}} = \frac{\text{FOM}_{\text{ext}}}{8.760\,\text{CF}} + \text{VOM}

Fuel is not included in that figure.

``storage``
-----------

Optional battery (BESS) price adder, off by default. See :ref:`apex_storage`
for what it adds and how to turn it on.

.. list-table::
   :header-rows: 1
   :widths: 34 12 54

   * - Field
     - Default
     - Meaning
   * - ``enabled``
     - ``false``
     - ``true`` or ``false`` (a JSON boolean, not a string)
   * - ``bess_power_frac_of_peak``
     - ``0.20``
     - battery power as a fraction of installed capacity (of the uprated
       capacity for uprate)
   * - ``bess_duration_hr``
     - ``4.0``
     - hours of storage
   * - ``energy_cost_per_kwh``
     - ``391.0``
     - USD2022 $/kWh, escalated 1.1x for ``USD2025``
   * - ``power_cost_per_kw``
     - ``363.0``
     - USD2022 $/kW, escalated 1.1x for ``USD2025``
   * - ``grid_connection_cost_per_kwe``
     - ``100.0``
     - USD2022 $/kW, escalated 1.1x for ``USD2025``
   * - ``fom_fraction_of_overnight_capex``
     - ``0.025``
     - annual fixed O&M as a fraction of the overnight cost
   * - ``battery_life_years``
     - ``15``
     - replacement interval, integer >= 1
   * - ``bess_itc_rate``
     - ``0.30``
     - storage ITC, 0 to 1 (no PTC for storage)
   * - ``construction_years``
     - ``1``
     - build time, integer >= 1
   * - ``construction_spend_fractions``
     - ``[1.0]``
     - one fraction per construction year, adding up to 1

.. code-block:: json

   "storage": {"enabled": true, "bess_duration_hr": 6}

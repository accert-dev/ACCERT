.. _apex:

APEX
====

APEX (Argonne Power Purchase Agreement Explorer) turns a plant cost into an
electricity price. For a nuclear plant serving a data center it calculates the
overnight capital cost, the LCOE, and three PPA prices, for greenfield,
coal-to-nuclear (C2N), and uprate projects. An optional battery storage adder
can be added to every price. It also includes uncertainty and sensitivity
tools and a separate tool for multi-unit supply reliability.

ACCERT answers what the plant costs to build. APEX takes that cost and
answers what price it implies. The two are linked through
``apex.integration.accert`` (the ``accert-apex`` command), which reads ACCERT's
OCC post-process output and writes it into an APEX input (see
:ref:`apex_coupling`).

APEX is part of the ACCERT package. The code is in ``src/apex``, the tests in
``test/apex``, and the example inputs in ``tutorial/apex``.

.. toctree::
   :maxdepth: 1

   install
   input
   running
   storage
   uncertainty
   reliability
   accert_coupling

Technical manual
----------------

The equations behind every APEX quantity are documented in the APEX
Technical Documentation, https://doi.org/10.2172/3915551. The LaTeX source is
`src/apex/doc/APEX_manual_ANL.tex
<https://github.com/accert-dev/ACCERT/blob/main/src/apex/doc/APEX_manual_ANL.tex>`_.
To build the PDF you need a TeX distribution with ``latexmk``:

.. code-block:: shell

   $ make -C src/apex/doc pdf

A change to an APEX equation, default, or model behavior should update the
code, the manual, the tests, and ``CHANGELOG.md`` in the same pull request.

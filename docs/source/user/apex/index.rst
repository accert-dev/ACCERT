.. _apex:

APEX
====

APEX (Argonne Power Purchase Agreement Explorer) turns a plant cost into an
electricity price. For a nuclear plant serving a data center it calculates the
overnight capital cost, the LCOE, and three PPA prices, for greenfield,
coal-to-nuclear (C2N), and uprate projects. It also includes a separate tool
for multi-unit supply reliability.

ACCERT answers what the plant costs to build. APEX takes that cost and
answers what price it implies. The two are linked through
``src/apex_bridge.py``, which reads ACCERT's OCC post-process output and
writes it into an APEX input (see :ref:`apex_coupling`).

The APEX source is in ``src/APEX``. Its own tests, tutorial inputs, and the
LaTeX technical manual are kept there.

.. toctree::
   :maxdepth: 1

   install
   input
   running
   reliability
   accert_coupling

Technical manual
----------------

The equations behind every APEX quantity are documented in the APEX
Technical Documentation, https://doi.org/10.2172/3915551. The LaTeX source is
`src/APEX/docs/manual/APEX_manual_ANL.tex
<https://github.com/accert-dev/ACCERT/blob/main/src/APEX/docs/manual/APEX_manual_ANL.tex>`_.
To build the PDF you need a TeX distribution with ``latexmk``:

.. code-block:: shell

   $ make -C src/APEX/docs/manual pdf

A change to an APEX equation, default, or model behavior should update the
code, the manual, the regression tests, and ``src/APEX/CHANGELOG.md`` in the
same pull request.

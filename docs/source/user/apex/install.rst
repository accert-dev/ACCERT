.. _apex_install:

Installing APEX
===============

APEX is pure Python and runs on Windows, macOS, and Linux. It needs no
database, network access, or Workbench. It does need **Python 3.11 or newer**,
which is one minor version above the ACCERT minimum.

1. Get ACCERT

   If you have not already cloned ACCERT, follow :doc:`../install` first.
   APEX is installed from the same checkout.

2. Create an environment (recommended)

   With conda:

   .. code-block:: shell

      $ conda create -n accert python=3.11
      $ conda activate accert

   or with venv:

   .. code-block:: shell

      $ python3.11 -m venv .venv
      $ source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1

3. Install ACCERT and APEX

   From the ACCERT repository root:

   .. code-block:: shell

      $ pip install -e .
      $ pip install -e src/APEX

   The editable install puts the ``apex`` package on the path and adds the
   ``apex`` and ``apex-reliability`` commands. APEX adds ``xlsxwriter`` to
   the ACCERT dependencies. ``numpy`` is held below 2.0 in both packages.

4. Check the install

   .. code-block:: shell

      $ apex --version
      $ python -c "import apex; print(apex.__version__, apex.MANUAL_REV)"

5. Run the tests (optional)

   APEX keeps its own test suite and pytest settings, so run it from
   ``src/APEX``:

   .. code-block:: shell

      $ cd src/APEX
      $ pip install -e ".[test]"
      $ pytest -q

   The bridge tests run with the normal ACCERT suite:

   .. code-block:: shell

      $ python -m pytest test/test_apex_bridge.py

.. note::

   ``src/apex_bridge.py`` can find APEX in ``src/APEX/src`` without the
   ``pip install`` step, but ``xlsxwriter``, ``openpyxl``, ``numpy``, and
   ``pandas`` still have to be installed. Installing APEX as above is the
   simpler option.

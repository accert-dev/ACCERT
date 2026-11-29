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

   APEX is a separate Python package. Installing ACCERT does not install
   it, so it takes one more command. From the ACCERT repository root:

   .. code-block:: shell

      $ python -m pip install -r requirements.txt     # ACCERT, as in the ACCERT install guide
      $ python -m pip install -e src/APEX             # APEX

   The second command puts the ``apex`` package on the path and adds the
   ``apex`` and ``apex-reliability`` commands. It only adds ``xlsxwriter``
   to what ACCERT already installs; ``numpy`` is held below 2.0 in both.
   With Python 3.10 pip refuses the APEX install, while ACCERT itself still
   works.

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

   The bridge tests run with the normal ACCERT suite. The ones that need
   APEX are skipped if it is not installed:

   .. code-block:: shell

      $ python -m pytest test/test_apex_bridge.py

If ``src/apex_bridge.py`` reports that APEX could not be loaded, step 3 was
skipped or the Python version is below 3.11.

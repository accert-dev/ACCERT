.. _apex_install:

Installing APEX
===============

APEX is part of ACCERT, so there is nothing separate to install. It is pure
Python, needs no database, network access, or Workbench, and uses the same
Python version as ACCERT (3.10 or newer).

1. Install ACCERT

   Follow :doc:`../install`. The ``requirements.txt`` step also installs what
   APEX needs (``xlsxwriter`` and ``openpyxl``).

2. Install the package (for the command-line tools)

   From the ACCERT repository root:

   .. code-block:: shell

      $ python -m pip install -e .

   This adds three commands: ``apex`` (pricing, plus the ``apex uq`` and
   ``apex sensitivity`` tools), ``apex-reliability``, and
   ``accert-apex`` (the ACCERT to APEX bridge). Scripts that add ``src`` to
   the Python path, like the ones in ``tutorial/apex``, work without this
   step.

3. Check the install

   .. code-block:: shell

      $ apex --version
      $ python -c "import apex; print(apex.__version__, apex.MANUAL_REV)"

4. Run the tests (optional)

   The APEX tests are under ``test/apex`` and run with the rest of the ACCERT
   suite. They carry the ``apex`` marker, so they can also be run on their
   own or left out:

   .. code-block:: shell

      $ python -m pytest              # everything in the default run
      $ python -m pytest -m apex      # APEX and bridge tests only
      $ python -m pytest -m "not apex"

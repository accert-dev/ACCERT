# ACCERT

ACCERT (the Algorithm for the Capital Cost Estimation of Reactor
Technologies) estimates reactor-facility costs item by item. It includes
capital-cost algorithms, a SQLite database, International Adjustment Tool
(IAT) and Cost Reduction Tool (CRT) workflows, and an interactive GUI for
reviewing results and visualizations.

ACCERT can integrate with the [NEAMS
Workbench](https://www.ornl.gov/project/neams-workbench) and can use
Workbench SON input files. The repository includes the SQLite database at
`src/accertdb.sqlite`.

## Requirements

The project metadata supports Python 3.10 and newer. The application and test
suite have been tested with Python 3.12. If you encounter compatibility
issues, check your Python version.

To use the local GUI, install the project dependencies from the repository root:

```bash
python -m pip install -r requirements.txt
```

This single requirements file includes the GUI runtime and test dependencies;
no separate GUI or development requirements file is needed. Conda is not
required by the project. NEAMS Workbench is only needed for Workbench-specific
workflows, not for the Python GUI.

## Start the GUI

Install Python and the project dependencies, then run the portable Python entry
point from the repository root:

```bash
python tutorial/gui/launch_gui.py
```

The command starts the local GUI server and opens the GUI in the default
browser. Python 3.10 or newer is required; the project has been tested with
Python 3.12. The Python GUI entry point is the supported startup path on macOS;
Windows and Linux launchers have not been separately tested.

## Basic GUI use

Choose an IAT-only, CRT-only, or connected IAT-then-CRT workflow. Select the
source and country, review the visible assumptions, expand advanced sections
when needed, and select **Run analysis**. Results include summary cards,
interactive charts, tables, and downloadable output files.

## Running tests

These commands use the pytest configuration in `pyproject.toml`:

```bash
# Quick default suite
python -m pytest

# GUI-related tests
python -m pytest -m gui

# Complete collected suite, including GUI and slow regression tests
python -m pytest -o addopts=""
```

## APEX

`src/apex` contains APEX, the Argonne Power Purchase Agreement Explorer, which
turns a plant cost into LCOE and PPA prices. It is installed with ACCERT.
`pip install -e .` adds the `apex`, `apex-reliability`, and `accert-apex`
commands; `accert-apex` passes the ACCERT OCC to APEX:

```bash
python -m pip install -e .
accert-apex -i tutorial/accert/AP1000.son \
    --scenario tutorial/apex/AP1000.apex.json --run
```

APEX also has an optional battery storage adder (`apex greenfield --bess`)
and uncertainty and sensitivity tools (`apex uq`, `apex sensitivity`), which
take a scenario JSON with `--input`.

The APEX tests are in `test/apex` and run with the rest of the suite;
`python -m pytest -m apex` runs only those.

## Documentation

More detailed ACCERT documentation is available at
[Read the Docs](https://accert.readthedocs.io/en/latest/index.html).

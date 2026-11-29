# APEX: Argonne Power Purchase Agreement Explorer

APEX computes the delivered-electricity economics of nuclear plants that serve
data centers: overnight capital cost, LCOE, and four PPA prices for greenfield,
coal-to-nuclear (C2N), and uprate projects. A separate tool estimates
multi-unit supply reliability. Equations are documented in the APEX Technical
Documentation, https://doi.org/10.2172/3915551.

Installation, input preparation, and usage are covered in the ACCERT
documentation under *User's Guide > APEX* (`docs/source/user/apex/` in the
ACCERT repository). The ACCERT to APEX bridge is `src/apex_bridge.py`.

## Quick start

From the ACCERT repository root, with Python 3.11 or newer:

```bash
pip install -e src/APEX
apex --version
apex greenfield --input src/APEX/tutorial/scenario_example.json --out run.xlsx
```

Run the APEX tests from this folder:

```bash
cd src/APEX
pip install -e ".[test]"
pytest -q
```

## Layout

```
src/apex/
  core/         equations only (no Excel, no I/O)
  io/           input/output dataclasses and the JSON loader
  scenarios/    greenfield / c2n / uprate over one shared engine
  reporting/    summary-workbook writer
  integration/  ACCERT override hooks (EXT_* values)
  reliability/  separate supply-reliability tool
  excel/        formula-live workbooks
  cli.py        apex greenfield|c2n|uprate|combine|reliability|excel|reliability-excel
docs/manual/    LaTeX source of the APEX Technical Documentation
test/           unit and workbook-parity tests
tutorial/       example scenario and reliability inputs
```

## License

Apache License 2.0. Copyright UChicago Argonne, LLC. See `LICENSE`.

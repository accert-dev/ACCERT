"""apex.core - pure equation layer.

No module here imports xlsxwriter or does file I/O. Most functions return numeric
values; selected helpers may also return FormulaSpec objects when
spreadsheet-formula metadata is required. This is the layer ACCERT calls
headlessly. Each module cites the relevant section of the APEX Technical
Documentation.
"""

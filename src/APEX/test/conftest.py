"""Shared pytest fixtures/helpers.

conftest.py is auto-discovered by pytest; anything defined here is available to
all tests without importing. We add src/ to sys.path so tests import the package
even without `pip install` (mirrors ACCERT's conftest pattern), and provide a
default ScenarioInput fixture and an Excel-cell comparison helper for the future
golden-file parity tests.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

# Make `import apex` work from a bare checkout (src-layout).
SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"


@pytest.fixture
def default_inputs():
    """A 1000 MWe single-unit greenfield base case."""
    from apex.io.inputs import ScenarioInput, TechnicalInputs
    return ScenarioInput(technical=TechnicalInputs(unit_capacity_mwe=1000.0, n_units=1))


def assert_close(a: float, b: float, rtol: float = 1e-9, atol: float = 1e-12):
    """Numeric parity helper for equation/golden tests."""
    assert math.isclose(a, b, rel_tol=rtol, abs_tol=atol), f"{a} != {b}"

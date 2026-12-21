"""APEX version and the manual revision it follows.

This is the APEX version, separate from the ACCERT version in pyproject.toml.
Bump __version__ when the ScenarioInput contract changes."""

__version__ = "0.2.0"

# The APEX Technical Documentation is the equation reference for this package.
MANUAL_REV = "APEX Technical Documentation v0.2.0 (Dec 2026)"
MANUAL_FILE = "src/apex/doc/APEX_manual_ANL.tex"
MANUAL_DOI = "https://doi.org/10.2172/3915551"


def default_filename(artifact: str) -> str:
    """Default output name with the APEX version in it, e.g.
    default_filename('Reliability') -> 'APEX_Reliability_v0.2.0.xlsx'."""
    return f"APEX_{artifact}_v{__version__}.xlsx"

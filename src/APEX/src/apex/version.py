"""Single source of truth for the package version and the manual revision it
tracks. `apex/__init__.py` imports __version__ from here; pyproject.toml keeps
the same number. Bump __version__ when the ScenarioInput contract changes."""

__version__ = "0.1.0"

# The APEX Technical Documentation is the equation reference for this package.
# Keeping the revision next to the code makes drift between docs and code visible.
MANUAL_REV = "APEX Technical Documentation (Sept 2026)"
MANUAL_FILE = "docs/manual/APEX_manual_ANL.tex"
MANUAL_DOI = "https://doi.org/10.2172/3915551"


def default_filename(artifact: str) -> str:
    """Professional, version-stamped default output name, e.g.
    default_filename('Reliability') -> 'APEX_Reliability_v0.1.0.xlsx'."""
    return f"APEX_{artifact}_v{__version__}.xlsx"

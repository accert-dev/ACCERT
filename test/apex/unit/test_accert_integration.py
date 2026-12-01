from apex.integration.accert import (
    apply_overrides_numeric,
    bypass_when_ext,
    wrap_with_override,
)
from apex.io.inputs import ExternalOverrides


def test_wrap_with_override():
    assert (
        wrap_with_override(
            "=A1+B1",
            "EXT_OCC_ENABLED",
            "EXT_OCC_VALUE",
        )
        == '=IF(EXT_OCC_ENABLED="Yes",EXT_OCC_VALUE,A1+B1)'
    )


def test_bypass_when_ext():
    assert (
        bypass_when_ext("=A1/B1", "EXT_X_ENABLED")
        == '=IF(EXT_X_ENABLED="Yes",1,A1/B1)'
    )


def test_apply_overrides_numeric():
    overrides = ExternalOverrides(
        occ=(True, 6200.0),
        fom=(True, 120.0),
        vom=(False, 99.0),
        contingency_pct=(True, 25.0),
    )

    effective = apply_overrides_numeric(
        overrides,
        occ=5000.0,
        fom=100.0,
        vom=3.0,
        contingency_pct=10.0,
    )

    assert effective["occ"] == 6200.0
    assert effective["fom"] == 120.0
    assert effective["vom"] == 3.0

    # Contingency is informational only.
    assert effective["contingency_pct"] == 10.0

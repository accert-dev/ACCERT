"""Regression tests for top-level reliability CLI delegation."""

from __future__ import annotations

import json

import pytest


def test_top_level_cli_delegates_secondary_role(capsys):
    """The top-level reliability command uses the standalone CLI."""
    from apex.cli import main as apex_main

    result = apex_main(
        [
            "reliability",
            "--nuclear-role",
            "Secondary",
            "--peak-demand-mw",
            "1000",
            "--reactor-size-mw",
            "100",
            "--summary",
            "--no-workbook",
        ]
    )

    captured = capsys.readouterr()
    assert result == 0
    assert "Nuclear role" in captured.out
    assert "Secondary" in captured.out


def test_top_level_cli_preserves_old_reliability_flags(capsys):
    """Previously documented reliability flags remain accepted."""
    from apex.cli import main as apex_main

    result = apex_main(
        [
            "reliability",
            "--nuclear-role",
            "Secondary",
            "--peak-demand",
            "1000",
            "--reactor-size",
            "100",
            "--summary",
            "--no-workbook",
        ]
    )

    captured = capsys.readouterr()
    assert result == 0
    assert "Secondary" in captured.out


def test_top_level_cli_preserves_mwe_as_peak_demand(capsys):
    """The old --mwe reliability fallback remains available."""
    from apex.cli import main as apex_main

    result = apex_main(
        [
            "reliability",
            "--nuclear-role",
            "Primary",
            "--mwe",
            "750",
            "--reactor-size",
            "100",
            "--summary",
            "--no-workbook",
        ]
    )

    captured = capsys.readouterr()
    assert result == 0
    assert "Nuclear capacity needed" in captured.out
    assert "750 MW" in captured.out


def test_top_level_cli_preserves_input_alias(tmp_path, capsys):
    """The old --input JSON flag remains accepted."""
    from apex.cli import main as apex_main

    config = tmp_path / "reliability.json"
    config.write_text(
        json.dumps(
            {
                "nuclear_role": "Secondary",
                "peak_demand_mw": 1000,
                "reactor_size_mw": 100,
                "grid_import_capacity_mw": 300,
                "diesel_total_capacity_mw": 100,
            }
        ),
        encoding="utf-8",
    )

    result = apex_main(
        [
            "reliability",
            "--input",
            str(config),
            "--summary",
            "--no-workbook",
        ]
    )

    captured = capsys.readouterr()
    assert result == 0
    assert "Secondary" in captured.out


def test_top_level_and_standalone_reliability_cli_match(capsys):
    """Both Python entry points produce identical output."""
    from apex.cli import main as apex_main
    from apex.reliability.cli import main as reliability_main

    arguments = [
        "--nuclear-role",
        "Secondary",
        "--peak-demand-mw",
        "1000",
        "--reactor-size-mw",
        "100",
        "--summary",
        "--no-workbook",
    ]

    assert apex_main(["reliability", *arguments]) == 0
    top_level_output = capsys.readouterr().out

    assert reliability_main(arguments) == 0
    standalone_output = capsys.readouterr().out

    assert top_level_output == standalone_output


def test_top_level_cli_rejects_unknown_role():
    """Invalid roles remain argparse errors."""
    from apex.cli import main as apex_main

    with pytest.raises(SystemExit):
        apex_main(["reliability", "--nuclear-role", "Tertiary", "--no-workbook"])

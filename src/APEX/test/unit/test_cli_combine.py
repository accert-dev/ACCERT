"""Tests for the combined-workbook CLI alias."""

from __future__ import annotations

import apex


def test_combine_cli_delegates_to_combined_builder(
    tmp_path,
    monkeypatch,
):
    """The combine alias invokes the combined Excel builder."""
    out = tmp_path / "combined.xlsx"
    calls: list[str] = []

    def fake_builder(path: str) -> str:
        calls.append(path)
        out.touch()
        return path

    monkeypatch.setattr(apex, "build_combined_excel", fake_builder)

    from apex.cli import main

    assert main(["combine", "--out", str(out)]) == 0
    assert calls == [str(out)]
    assert out.exists()
"""Uprate OCC-source selector tests (INL/RPT-25-89185 Table 2 vs APEX defaults)."""

from __future__ import annotations

from apex.scenarios.uprate import uprate_occ_per_kwe


def test_inl_2025_values():
    assert uprate_occ_per_kwe("MUR", "PWR", "INL 2025") == 1412
    assert uprate_occ_per_kwe("MUR", "BWR", "INL 2025") == 1412
    assert uprate_occ_per_kwe("SPU", "PWR", "INL 2025") == 7938
    assert uprate_occ_per_kwe("EPU", "PWR", "INL 2025") == 7938
    assert uprate_occ_per_kwe("EPU", "BWR", "INL 2025") == 3000
    assert uprate_occ_per_kwe("EPU+", "PWR", "INL 2025") == 7789
    assert uprate_occ_per_kwe("EPU+", "BWR", "INL 2025") == 2667


def test_default_values():
    assert uprate_occ_per_kwe("MUR", "PWR", "Default") == 5200
    assert uprate_occ_per_kwe("EPU", "BWR", "Default") == 5200
    assert uprate_occ_per_kwe("EPU+", "PWR", "Default") == 6400
    assert uprate_occ_per_kwe("EPU+", "BWR", "Default") == 5000

"""APEX output containers. Numeric results a caller (or ACCERT) reads back."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ModeResults:
    """The four pricing modes, standard and phased ($/MWh). Mirrors the headline
    outputs of the legacy scripts (mode1_lcoe_std, mode2_ppa_std, ...)."""
    mode1_lcoe_std: float = 0.0          # standard LCOE, 60-yr
    mode1_lcoe_phased: float = 0.0
    mode2_ppa_std: float = 0.0           # Two-Part PPA
    mode2_ppa_phased: float = 0.0
    mode3_ppa_std: float = 0.0           # Shared-Risk PPA
    mode3_ppa_phased: float = 0.0
    mode4_ppa_std: float = 0.0           # Mankala PPA
    mode4_ppa_phased: float = 0.0


@dataclass(frozen=True)
class ScenarioResult:
    """Everything a run produces. `modes` holds the prices; the rest are the
    intermediate quantities useful for tracing/QA. `xlsx_path` is set when the
    run wrote a workbook, else None (headless numeric run)."""
    modes: ModeResults = field(default_factory=ModeResults)
    occ_1st_unit_per_kwe: float = 0.0
    effective_avg_occ_per_kwe: float = 0.0
    tci_all_at_once_per_kwe: float = 0.0
    capacity_factor: float = 0.0
    total_cap_mwe: float = 0.0
    gcc_per_kwe: float = 0.0
    xlsx_path: str | None = None
    notes: tuple[str, ...] = ()

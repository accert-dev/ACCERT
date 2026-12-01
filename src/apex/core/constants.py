"""Scenario-agnostic constants shared by all three APEX scenarios.

These values were duplicated across the original scenario scripts; here they live
once. Sources are the APEX Technical Documentation
and the papers it cites: MACRS schedules (§2.2 PVD), learning rate (§3.3),
multi-unit savings (§3.4), dollar-year multiplier (§3.1), COP polynomials (§5.2).
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# MACRS depreciation schedules (fraction of basis depreciated each year).
# Each list must sum to 1.0. Used by core/macrs.py to build the PVD term.
# --------------------------------------------------------------------------
# 15-year MACRS property, expressed over 16 entries (half-year convention).
MACRS_15YR: tuple[float, ...] = (
    0.0500, 0.0950, 0.0855, 0.0770, 0.0693, 0.0623, 0.0590, 0.0590,
    0.0591, 0.0590, 0.0591, 0.0590, 0.0591, 0.0590, 0.0591, 0.0295,
)
# 5-year MACRS property (used for 45Y/48E tax-credit paths).
MACRS_5YR: tuple[float, ...] = (0.2000, 0.3200, 0.1920, 0.1152, 0.1152, 0.0576)

# --------------------------------------------------------------------------
# Data-center characterization polynomials in COP (cooling coeff. of perf.).
# Coefficients are [c3, c2, c1, c0] for  y = c3*COP^3 + c2*COP^2 + c1*COP + c0.
# --------------------------------------------------------------------------
COP_IT_POLY: tuple[float, float, float, float] = (0.0004, -0.0099, 0.086, 0.4269)
COP_DC_POLY: tuple[float, float, float, float] = (-0.0008, 0.018, -0.1459, 1.3197)

# --------------------------------------------------------------------------
# Learning curve:  LR = LR_A * P^LR_B  (P = per-unit capacity in MWe).
# For P=1000 MWe this gives ~8.1% per the APEX manual.
# --------------------------------------------------------------------------
LR_A: float = 0.145
LR_B: float = -0.083

# Multi-unit fixed-O&M scaling factor:  (FOM_MULTI_A / N + FOM_MULTI_B).
FOM_MULTI_A: float = 0.53
FOM_MULTI_B: float = 0.47

# Cost vintage escalation: USD2022 -> USD2025 multiplier.
USD2025_MULTIPLIER: float = 1.10

# Batch-learning exponent used in the OCC multi-unit bulk-saving term (u^EXP)/u.
OCC_BATCH_LEARNING_EXP: float = 0.825

"""Scenario check for Exclusive Links sell children dropped despite a forecast above the floor (v0.27.0).

Paper trading only. Nothing here sends an order.

v0.25.0 dropped-child-aware candidates treat a discharge hour as "expected to be dropped" only when the
candidate's own ex-ante price path is below the sell floor. A sell child can still be rejected when that
path is above the floor but the realised price falls below it. This module estimates, for every hour,
the probability that the realised day-ahead price is below the sell floor from the forecaster's own
recent errors (fan-residual scenarios, as in v0.15.0): scenario_s = path + (realised_d - p50_d) of a
past delivery day d that is already public at gate closure.

    p_drop(h) = share of scenarios with scenario price at h < sell floor

A discharge hour is flagged when p_drop(h) >= threshold, even if the path itself is above the floor.
The candidate is then re-optimised with discharge forbidden in the flagged hours (same loop as v0.25.0).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from gridpilot_forecast.exclusive_links import _EPS, _net


def scenario_below_floor_probability(path: pd.Series, p50: pd.Series, scenarios: list[pd.Series],
                                     sell_floor: float = 0.0) -> pd.Series:
    """Share of fan-residual scenarios in which the candidate path lands below ``sell_floor``.

    ``scenarios`` are centred on today's P50 (``fan_residual_scenarios``). Each is shifted by
    ``path - p50`` so the error distribution is applied around the candidate's own path.
    Returns NaN for every hour when no scenarios are given.
    """
    path = path.astype(float)
    if not scenarios:
        return pd.Series(np.nan, index=path.index)
    shift = (path - p50.astype(float).reindex(path.index)).to_numpy()
    hits = np.zeros(len(path))
    for s in scenarios:
        sp = s.astype(float).reindex(path.index).to_numpy() + shift
        hits += (sp < float(sell_floor)).astype(float)
    return pd.Series(hits / len(scenarios), index=path.index)


def scenario_drop_hours(plan: dict, prob: pd.Series, threshold: float) -> list:
    """Net discharge hours of ``plan`` whose scenario drop probability is >= ``threshold``."""
    if not 0.0 < float(threshold) <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    out = []
    for t in prob.index:
        p = prob.loc[t]
        if _net(plan.get(t)) < -_EPS and np.isfinite(p) and float(p) >= float(threshold):
            out.append(t)
    return out

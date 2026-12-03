"""v0.15.0: CVaR scenarios anchored on the forecast P50 and spread by its own past errors (synthetic, paper only)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_forecast.cvar_lp import fan_residual_scenarios


def _day(d: str, vals) -> pd.DataFrame:
    idx = pd.date_range(d, periods=len(vals), freq="h", tz="Europe/Berlin")
    v = np.asarray(vals, float)
    return pd.DataFrame({"p10": v - 10, "p50": v, "p90": v + 10}, index=idx)


def test_scenarios_are_p50_plus_past_errors_and_causal():
    fans = {f"2026-03-{i:02d}": _day(f"2026-03-{i:02d}", np.full(24, 50.0)) for i in range(1, 16)}
    realised = pd.concat([f["p50"] + (i + 1.0) for i, f in enumerate(fans.values())])  # day i error = i + 1
    today = pd.Series(np.linspace(20, 80, 24), index=pd.date_range("2026-03-16", periods=24, freq="h", tz="Europe/Berlin"))
    sc = fan_residual_scenarios(today, fans, realised, n_days=60, min_days=10)
    assert len(sc) == 15
    errs = sorted(float((s - today).mean()) for s in sc)
    assert errs == pytest.approx([float(i) for i in range(1, 16)])
    assert all(s.index.equals(today.index) for s in sc)
    # a day whose realised prices are not public yet is skipped (causal)
    cut = realised[realised.index < pd.Timestamp("2026-03-15", tz="Europe/Berlin")]
    assert len(fan_residual_scenarios(today, fans, cut, min_days=10)) == 14
    # most recent days first, capped at n_days
    sc5 = fan_residual_scenarios(today, fans, realised, n_days=5, min_days=1)
    assert sorted(round(float((s - today).mean())) for s in sc5) == [11, 12, 13, 14, 15]


def test_too_few_days_returns_empty_and_dst_fallback():
    fans = {"2026-03-28": _day("2026-03-28", np.full(24, 50.0)), "2026-03-29": _day("2026-03-29", np.full(23, 50.0))}
    realised = pd.concat([f["p50"] + 5.0 for f in fans.values()])
    today = pd.Series(np.full(24, 60.0), index=pd.date_range("2026-03-30", periods=24, freq="h", tz="Europe/Berlin"))
    assert fan_residual_scenarios(today, fans, realised, min_days=10) == []
    sc = fan_residual_scenarios(today, fans, realised, min_days=2)
    # the 23-hour DST day has no 02:00 hour: that hour falls back to the day's mean error (5)
    assert all(np.allclose(s.to_numpy(), 65.0) for s in sc)

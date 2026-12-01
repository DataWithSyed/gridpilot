"""v0.14.0: causal online quantile-tracking calibration of P10/P90 fans (paper only)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_forecast.fan_calibration import OnlineFanCalibrator, fan_scores, make_calibrator, pinball


def _fan(day: str, p10=-1.0, p50=0.0, p90=1.0, n=24):
    idx = pd.date_range(day, periods=n, freq="h", tz="Europe/Berlin")
    return pd.DataFrame({"p10": p10, "p50": p50, "p90": p90}, index=idx)


def test_apply_keeps_p50_and_ordering():
    cal = OnlineFanCalibrator(lr=10.0, m_lo=-5.0, m_hi=3.0)  # negative margin may narrow a tail ...
    out = cal.apply(_fan("2026-01-05"))
    assert (out["p50"] == 0.0).all()
    assert (out["p90"] == 4.0).all()
    assert (out["p10"] == 0.0).all()  # ... but never past the P50


def test_one_update_per_day_uses_the_applied_band():
    f = _fan("2026-01-05")
    y = pd.Series(5.0, index=f.index)  # every hour above P90
    cal = OnlineFanCalibrator(lr=48.0)
    cal.update(f, y, day="2026-01-05")
    assert cal.n_updates == 1
    assert cal.m_hi == pytest.approx(48.0 * (1.0 - 0.10))
    assert cal.m_lo == pytest.approx(48.0 * (0.0 - 0.10))
    # next day: band now reaches 1 + 43.2, so y = 5 is inside -> m_hi falls by lr * alpha
    cal.update(_fan("2026-01-06"), pd.Series(5.0, index=_fan("2026-01-06").index), day="2026-01-06")
    assert cal.m_hi == pytest.approx(48.0 * 0.9 - 48.0 * 0.1)


def test_tracking_reaches_nominal_coverage_on_underdispersed_fan():
    rng = np.random.default_rng(0)
    cal = OnlineFanCalibrator(lr=1.0)
    hits = []
    for d in pd.date_range("2025-01-01", periods=400, freq="D"):
        f = _fan(str(d.date()), p10=-0.5, p90=0.5)  # true N(0,1): raw coverage ~38 %
        y = pd.Series(rng.normal(0, 1, 24), index=f.index)
        c = cal.apply(f)
        hits.append(((y >= c["p10"]) & (y <= c["p90"])).mean())
        cal.update(f, y, day=str(d.date()))
    assert np.mean(hits[100:]) == pytest.approx(0.80, abs=0.03)


def test_missing_prices_do_not_update_and_unknown_kind_raises():
    cal = OnlineFanCalibrator()
    f = _fan("2026-01-05")
    cal.update(f, pd.Series(dtype=float), day="x")
    assert cal.n_updates == 0 and cal.m_hi == 0.0
    assert make_calibrator("none") is None
    with pytest.raises(ValueError):
        make_calibrator("isotonic")


def test_scores_and_pinball():
    f = _fan("2026-01-05")
    y = pd.Series(np.r_[np.full(12, 0.0), np.full(12, 2.0)], index=f.index)
    s = fan_scores({"d": f}, y)
    assert s["coverage_p10_p90"] == pytest.approx(0.5)
    assert s["miss_above_p90"] == pytest.approx(0.5) and s["miss_below_p10"] == 0.0
    assert s["mean_width_eur_mwh"] == pytest.approx(2.0)
    assert pinball(np.array([1.0]), np.array([0.0]), 0.9) == pytest.approx(0.9)

"""v0.21.0: price-impact slope by residual-load bucket (paper only, PROXY)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_backtest.costs import SOURCED_COSTS
from gridpilot_core.battery import BatteryConfig, BatteryState
from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs
from gridpilot_forecast.exclusive_links import build_exclusive_links, impacted_prices
from gridpilot_forecast.price_impact import (assign_bucket, bucket_edges, bucket_slopes,
                                             hourly_impact_series)
from gridpilot_core.strategy import Decision

HOURS = pd.date_range("2026-03-10", periods=24, freq="h", tz="Europe/Berlin")


def _bucketed_data(slopes=(0.002, 0.004, 0.006)):
    idx = pd.date_range("2025-01-01", periods=24 * 90, freq="h", tz="Europe/Berlin")
    rng = np.random.default_rng(1)
    x = pd.Series(rng.uniform(0, 60000, len(idx)), index=idx)
    edges = bucket_edges(x, 3)
    b = assign_bucket(x.to_numpy(), edges)
    # price depends on the level of each day plus a bucket-specific within-day slope
    xm = x - x.groupby(idx.date).transform("mean")
    # slopes act on the level; the within-day regression is biased when slopes differ by bucket, so
    # check ordering and that a single slope is recovered exactly instead
    day_level = pd.Series(np.repeat(rng.normal(0, 50, 90), 24), index=idx)
    p = pd.Series(np.asarray(slopes)[b] * xm.to_numpy(), index=idx) + day_level + rng.normal(0, 0.5, len(idx))
    return p, x, edges


def test_bucket_edges_and_assignment():
    x = pd.Series(np.arange(100.0))
    e = bucket_edges(x, 5)
    assert len(e) == 4 and np.all(np.diff(e) > 0)
    b = assign_bucket(np.array([-5.0, 1000.0]), e)
    assert b[0] == 0 and b[1] == 4
    counts = np.bincount(assign_bucket(x.to_numpy(), e), minlength=5)
    assert counts.min() >= 19


def test_bucket_slopes_recover_bucket_specific_slopes():
    p, x, edges = _bucketed_data()
    r = bucket_slopes(p, x, edges)
    got = np.asarray(r["slopes_eur_mwh_per_mw"])
    assert got[0] < got[1] < got[2]
    p1, x1, e1 = _bucketed_data((0.004, 0.004, 0.004))
    assert np.asarray(bucket_slopes(p1, x1, e1)["slopes_eur_mwh_per_mw"]) == pytest.approx([0.004] * 3, rel=0.02)
    assert sum(r["hours_per_bucket"]) == r["hours"] and r["hours"] >= len(x) - 24
    assert 0.002 < r["pooled_slope_eur_mwh_per_mw"] < 0.006


def test_hourly_series_uses_bucket_slope_and_fills_missing():
    idx = pd.date_range("2026-01-01", periods=4, freq="h", tz="UTC")
    rl = pd.Series([0.0, 10.0, 20.0, np.nan], index=idx)
    k = hourly_impact_series(rl, np.array([5.0, 15.0]), [1e-6, 2e-6, 3e-6], fleet_mw=1000.0)
    assert list(k.iloc[:3]) == pytest.approx([1e-3, 2e-3, 3e-3])
    assert k.iloc[3] == pytest.approx(2e-3)  # missing regressor -> mean slope


def _lp_setup():
    idx = pd.date_range("2026-03-02", periods=24, freq="h", tz="Europe/Berlin")
    hod = np.r_[np.full(6, 40.0), np.full(6, 120.0), np.full(6, 30.0), np.full(6, 160.0)]
    batt = BatteryConfig(degradation_eur_per_mwh=0.0)
    return pd.Series(hod, index=idx), batt, BatteryState(soc=batt.soc_min)


def _arr(plan, idx):
    return np.array([[plan[t].charge_mw, plan[t].discharge_mw] for t in idx])


def test_constant_k_sequence_matches_scalar_and_varying_k_changes_plan():
    px, batt, st = _lp_setup()
    a = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=4e-3)
    b = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=np.full(24, 4e-3))
    assert np.allclose(_arr(a, px.index), _arr(b, px.index), atol=1e-6)
    # 8 segments put the solution on a coarse grid; 64 segments resolve the shift toward cheap-impact hours
    kv = np.where(np.arange(24) < 12, 0.2e-3, 40e-3)
    a64 = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=4e-3, impact_segments=64)
    c = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=kv, impact_segments=64)
    assert not np.allclose(_arr(a64, px.index), _arr(c, px.index), atol=1e-4)
    # hours with the cheaper impact carry at least as much charging as with a constant k
    assert _arr(c, px.index)[:12, 0].sum() >= _arr(a64, px.index)[:12, 0].sum() - 1e-6
    with pytest.raises(ValueError):
        solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=np.full(23, 1e-3))
    with pytest.raises(ValueError):
        solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=-np.ones(24))


def test_impacted_prices_accept_per_hour_k():
    p = {t: Decision() for t in HOURS}
    p[HOURS[2]] = Decision(charge_mw=1.0)
    p[HOURS[18]] = Decision(discharge_mw=0.9)
    fam = build_exclusive_links({"lock": p}, HOURS, SOURCED_COSTS)
    alt = fam.alternatives[0]
    px = pd.Series(80.0, index=HOURS)
    ks = pd.Series(4.0, index=HOURS)
    pd.testing.assert_series_equal(impacted_prices(alt, px, ks), impacted_prices(alt, px, 4.0))
    ks2 = ks.copy()
    ks2.iloc[2] = 10.0
    ks2.iloc[18] = 2.0
    pa = impacted_prices(alt, px, ks2)
    assert pa.iloc[2] == pytest.approx(90.0) and pa.iloc[18] == pytest.approx(80.0 - 1.8)
    with pytest.raises(ValueError):
        impacted_prices(alt, px, -ks)

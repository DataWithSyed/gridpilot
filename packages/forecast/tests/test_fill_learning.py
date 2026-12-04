"""v0.16.0: fan-scaled schedule-anchored bids and the causal fill learner (synthetic, paper only)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.battery import BatteryConfig
from gridpilot_core.strategy import Decision
from gridpilot_forecast.fill_learning import FillLearner, build_shaded_anchored_curves, replay_day

IDX = pd.date_range("2026-03-02", periods=4, freq="h", tz="Europe/Berlin")
FAN = pd.DataFrame({"p10": [20.0, 20, 90, 90], "p50": [40.0, 40, 120, 120], "p90": [60.0, 60, 150, 150]}, index=IDX)
PLAN = {IDX[0]: Decision(charge_mw=1.0), IDX[1]: Decision(charge_mw=0.4, discharge_mw=0.1),
        IDX[2]: Decision(discharge_mw=1.0)}
BATT = BatteryConfig(power_mw=1.0, energy_mwh=2.0, degradation_eur_per_mwh=0.0)
COSTS = ExecutionCosts(0.0, 0.0, 0.0, label="zero")


def test_curve_limits_and_lock_equivalence():
    c = build_shaded_anchored_curves(FAN, PLAN, 0.5, power_mw=1.0)
    assert c[IDX[0]].buy_steps[0].limit_eur_mwh == pytest.approx(40 + 0.5 * 20)
    assert c[IDX[1]].buy_steps[0].quantity_mw == pytest.approx(0.3)  # netted
    assert c[IDX[2]].sell_steps[0].limit_eur_mwh == pytest.approx(120 - 0.5 * 30)
    assert not c[IDX[3]].buy_steps and not c[IDX[3]].sell_steps  # no planned volume -> no offer
    lock = build_shaded_anchored_curves(FAN, PLAN, math.inf, power_mw=1.0)
    for px in (-500.0, 0.0, 999.0):  # k = inf fills every planned MW at any price
        assert lock[IDX[0]].accepted_volume(px) == (1.0, 0.0)
        assert lock[IDX[2]].accepted_volume(px) == (0.0, 1.0)
    with pytest.raises(ValueError):
        build_shaded_anchored_curves(FAN, PLAN, -1.0, power_mw=1.0)


def test_replay_skips_unfavourable_fills():
    px = pd.Series([70.0, 30.0, 100.0, 0.0], index=IDX)  # hour 0 above charge limit (50), hour 2 below sell (105)
    tight = build_shaded_anchored_curves(FAN, PLAN, 0.5, power_mw=1.0)
    lock = build_shaded_anchored_curves(FAN, PLAN, math.inf, power_mw=1.0)
    cash_t, soc_t, thr_t = replay_day(tight, px, BATT, 0.2, COSTS)
    cash_l, soc_l, thr_l = replay_day(lock, px, BATT, 0.2, COSTS)
    assert thr_t == pytest.approx(0.3)  # only the 30 EUR/MWh charge fills
    assert cash_t == pytest.approx(-0.3 * 30.0)
    assert thr_l == pytest.approx(2.3) and cash_l == pytest.approx(-70 - 0.3 * 30 + 100)


def _days(n=14, bias=0.0):
    """Fans and realised prices: realised = fan p50 + bias + noise, a charge-then-discharge plan per day."""
    rng = np.random.default_rng(1)
    fans, plans, prices = {}, {}, []
    for d in range(n):
        idx = pd.date_range(pd.Timestamp("2026-03-02") + pd.Timedelta(days=d), periods=24, freq="h", tz="Europe/Berlin")
        p50 = np.r_[np.full(12, 40.0), np.full(12, 140.0)]
        fans[str(idx[0].date())] = pd.DataFrame({"p10": p50 - 30, "p50": p50, "p90": p50 + 30}, index=idx)
        plans[str(idx[0].date())] = {t: (Decision(charge_mw=1.0) if h in (2, 3) else Decision(discharge_mw=1.0) if h in (18, 19)
                                         else Decision()) for h, t in enumerate(idx)}
        prices.append(pd.Series(p50 + bias + rng.normal(0, 20, 24), index=idx))
    return fans, plans, pd.concat(prices)


def test_learner_is_causal_falls_back_and_learns():
    fans, plans, px = _days()
    L = FillLearner(BATT, COSTS, min_days=5, lookback_days=60)
    for i, day in enumerate(sorted(fans)):
        L.record_plan(day, fans[day], plans[day])
        L.record_start_soc(day, 0.5)
    seen = px[px.index < pd.Timestamp("2026-03-05", tz="Europe/Berlin")]  # 3 public days only
    assert math.isinf(L.choose("2026-03-06", seen)) and L.log[-1]["source"] == "lock_fallback"
    k = L.choose("2026-03-16", px)
    e = L.log[-1]
    assert e["n_days"] == 14 and e["source"] == "learned"
    # days after the delivery day are never used
    L2 = FillLearner(BATT, COSTS, min_days=5)
    for day in sorted(fans):
        L2.record_plan(day, fans[day], plans[day]); L2.record_start_soc(day, 0.5)
    L2.choose("2026-03-09", px)
    assert L2.log[-1]["n_days"] == 7
    assert k in L.grid
    with pytest.raises(ValueError):
        FillLearner(BATT, COSTS, grid=(0.0, 1.0))  # the lock must be in the grid

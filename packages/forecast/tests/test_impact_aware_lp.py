"""v0.20.0: impact-aware cost-aware LP (paper only)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_backtest.costs import SOURCED_COSTS
from gridpilot_core.battery import BatteryConfig, BatteryState
from gridpilot_forecast.cost_aware_lp import impact_segment_costs, solve_day_lp_with_costs
from gridpilot_forecast.price_impact import impact_cost


def _setup():
    idx = pd.date_range("2026-03-02", periods=24, freq="h", tz="Europe/Berlin")
    hod = np.r_[np.full(6, 40.0), np.full(6, 120.0), np.full(6, 30.0), np.full(6, 160.0)]
    batt = BatteryConfig(degradation_eur_per_mwh=0.0)
    return pd.Series(hod, index=idx), batt, BatteryState(soc=batt.soc_min)


def _arrays(plan, idx):
    gin = np.array([plan[t].charge_mw for t in idx])
    gout = np.array([plan[t].discharge_mw for t in idx])
    return gin, gout


def _impacted_cash(px, gin, gout, k):
    return float(np.sum(px.to_numpy() * (gout - gin))) - impact_cost(gin, gout, k)


def test_zero_impact_is_unchanged():
    px, batt, st = _setup()
    a = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS)
    b = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=0.0)
    assert np.allclose(_arrays(a, px.index), _arrays(b, px.index))


def test_segment_costs_integrate_to_quadratic():
    w, c = impact_segment_costs(1.0, 3.0, 8)
    assert w == pytest.approx(0.125)
    assert float(np.sum(c * w)) == pytest.approx(3.0 * 1.0 ** 2)  # k q^2 at full power


def test_impact_aware_plan_spreads_power_and_wins_under_impact():
    px, batt, st = _setup()
    k = 40.0  # large, to force a visible effect
    taker = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS)
    aware = solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=k, impact_segments=16)
    gi_t, go_t = _arrays(taker, px.index)
    gi_a, go_a = _arrays(aware, px.index)
    assert gi_a.max() < gi_t.max() - 1e-6  # lower peak power
    assert (gi_a > 1e-6).sum() > (gi_t > 1e-6).sum()  # more hours used
    assert _impacted_cash(px, gi_a, go_a, k) > _impacted_cash(px, gi_t, go_t, k)
    assert not ((gi_a > 1e-6) & (go_a > 1e-6)).any()  # no simultaneous charge and discharge


def test_negative_impact_rejected():
    px, batt, st = _setup()
    with pytest.raises(ValueError):
        solve_day_lp_with_costs(px, batt, st, SOURCED_COSTS, impact_eur_mwh_per_mw=-1.0)

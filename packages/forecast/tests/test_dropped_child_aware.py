"""v0.25.0: dropped-child-aware Exclusive Links candidates (paper only, no orders)."""
from __future__ import annotations

import pandas as pd
import pytest

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.battery import BatteryConfig, BatteryState
from gridpilot_core.strategy import Decision
from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs
from gridpilot_forecast.exclusive_links import (
    build_exclusive_links,
    clear_exclusive_links,
    expected_dropped_sell_hours,
    plan_signature,
    simulate_executed_schedule,
)

HOURS = pd.date_range("2025-05-10", periods=24, freq="h", tz="Europe/Berlin")
COSTS = ExecutionCosts(fee_eur_per_mwh=0.05, slippage_eur_per_mwh=0.0, degradation_eur_per_mwh=5.0)
BATT = BatteryConfig(degradation_eur_per_mwh=0.0)


def _plan(spec):
    p = {t: Decision() for t in HOURS}
    for h, v in spec.items():
        p[HOURS[h]] = Decision(charge_mw=v) if v > 0 else Decision(discharge_mw=-v)
    return p


def test_expected_dropped_sell_hours_uses_path_and_floor():
    plan = _plan({11: 1.0, 12: -0.9, 13: 0.9, 20: -1.0})
    path = pd.Series(50.0, index=HOURS)
    path.iloc[12] = -54.0
    assert expected_dropped_sell_hours(plan, path, 0.0) == [HOURS[12]]
    # a charge hour below the floor is not a sell child
    path.iloc[11] = -60.0
    assert expected_dropped_sell_hours(plan, path, 0.0) == [HOURS[12]]
    # floor below the price: nothing expected to drop
    assert expected_dropped_sell_hours(plan, path, -100.0) == []
    # price exactly at the floor is in the money (surplus 0 accepted)
    path.iloc[12] = 0.0
    assert expected_dropped_sell_hours(plan, path, 0.0) == []


def test_forbid_discharge_default_is_unchanged_and_blocks_hour():
    px = pd.Series(60.0, index=HOURS)
    px.iloc[[11, 13, 14]] = -40.0
    px.iloc[12] = -10.0
    px.iloc[[20, 21]] = 150.0
    st = BatteryState(soc=0.05)
    a = solve_day_lp_with_costs(px, BATT, st, COSTS)
    b = solve_day_lp_with_costs(px, BATT, st, COSTS, forbid_discharge_at=None)
    assert plan_signature(a, HOURS) == plan_signature(b, HOURS)
    c = solve_day_lp_with_costs(px, BATT, st, COSTS, forbid_discharge_at=[HOURS[12]])
    assert c[HOURS[12]].discharge_mw == pytest.approx(0.0)
    d = solve_day_lp_with_costs(px, BATT, st, COSTS, impact_eur_mwh_per_mw=3.0, forbid_discharge_at=[HOURS[12]])
    assert d[HOURS[12]].discharge_mw == pytest.approx(0.0)


def test_executed_schedule_clips_charge_after_dropped_discharge():
    # charge 1.0 at 11, discharge 0.902 at 12, charge 0.895 at 13, charge 1.0 at 14
    plan = _plan({11: 1.0, 12: -0.9025, 13: 0.894737, 14: 1.0, 20: -1.0, 21: -0.71})
    full = simulate_executed_schedule(plan, HOURS, BATT, 0.05)
    assert full[HOURS[14]][0] == pytest.approx(1.0, abs=1e-6)
    dropped = simulate_executed_schedule(plan, HOURS, BATT, 0.05, dropped=[HOURS[12]])
    assert dropped[HOURS[12]] == (0.0, 0.0)
    assert dropped[HOURS[11]][0] == pytest.approx(1.0)
    assert dropped[HOURS[14]][0] == pytest.approx(0.0, abs=1e-6)  # battery full: 14:00 charge clipped
    assert dropped[HOURS[20]][1] == pytest.approx(1.0)


def test_clearing_value_of_dropped_child_counts_infeasible_parent_charge():
    # The exchange values the parent in full even when a dropped child makes a later charge infeasible.
    vol = _plan({11: 1.0, 12: -0.9025, 13: 0.894737, 14: 1.0, 20: -1.0, 21: -0.71})
    lock = _plan({13: 0.894737, 14: 1.0, 20: -1.0, 21: -0.71})
    fam = build_exclusive_links({"lock": lock, "vol_hi": vol}, HOURS, COSTS)
    px = pd.Series(80.0, index=HOURS)
    px.iloc[11], px.iloc[12], px.iloc[13], px.iloc[14] = -22.88, -58.48, -114.53, -110.51
    px.iloc[20], px.iloc[21] = 163.20, 129.49
    res = clear_exclusive_links(fam, px)
    assert res["chosen"] == "vol_hi" and res["n_dropped_children"] == 1
    assert res["per_alt"]["vol_hi"]["value"] > res["per_alt"]["lock"]["value"]

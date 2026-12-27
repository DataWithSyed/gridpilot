"""v0.27.0: scenario check for Exclusive Links sell children dropped despite a forecast above the floor."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridpilot_forecast.xlinks_scenario_drop import scenario_below_floor_probability, scenario_drop_hours
from gridpilot_simulator.engine import SimConfig, _scenario_drop_plans


def _hours():
    return pd.date_range("2026-03-10", periods=24, freq="h", tz="Europe/Berlin")


def test_default_off_cli_and_validation():
    assert SimConfig().xlinks_scenario_drop_threshold is None
    assert SimConfig(xlinks_scenario_drop_threshold=0.5).xlinks_scenario_drop_threshold == 0.5
    with pytest.raises(ValueError):
        SimConfig(xlinks_scenario_drop_threshold=0.0)
    with pytest.raises(ValueError):
        SimConfig(xlinks_scenario_drop_threshold=1.5)
    cli = (Path(__file__).resolve().parents[1] / "src" / "gridpilot_simulator" / "cli.py").read_text()
    assert "--xlinks-scenario-drop-threshold" in cli


def test_probability_counts_scenarios_below_floor_and_shifts_to_path():
    h = _hours()
    p50 = pd.Series(10.0, index=h)
    scen = [pd.Series(v, index=h) for v in (-5.0, 2.0, 12.0, 30.0)]  # errors -15, -8, +2, +20
    p = scenario_below_floor_probability(p50, p50, scen, 0.0)
    assert np.allclose(p, 0.25)
    # a candidate path 20 above P50: scenario prices 5, 12, 22, 40 -> none below 0
    p2 = scenario_below_floor_probability(p50 + 20.0, p50, scen, 0.0)
    assert np.allclose(p2, 0.0)
    assert scenario_below_floor_probability(p50, p50, [], 0.0).isna().all()


def test_scenario_drop_hours_only_discharge_hours():
    from gridpilot_core.strategy import Decision
    h = _hours()
    plan = {h[3]: Decision(discharge_mw=1.0), h[5]: Decision(charge_mw=1.0), h[7]: Decision(discharge_mw=1.0)}
    prob = pd.Series(0.1, index=h)
    prob.iloc[3] = 0.6
    prob.iloc[5] = 0.9
    assert scenario_drop_hours(plan, prob, 0.5) == [h[3]]
    with pytest.raises(ValueError):
        scenario_drop_hours(plan, prob, 0.0)


def _setup():
    from gridpilot_backtest.costs import ExecutionCosts
    from gridpilot_core.battery import BatteryConfig, BatteryState
    from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs
    h = _hours()
    fan = pd.DataFrame({"p10": 30.0, "p50": 60.0, "p90": 90.0}, index=h)
    fan.iloc[[2, 3], :] = 20.0
    fan.iloc[[18, 19], :] = 140.0
    costs = ExecutionCosts(fee_eur_per_mwh=0.05, slippage_eur_per_mwh=0.0, degradation_eur_per_mwh=5.0)
    batt = BatteryConfig(degradation_eur_per_mwh=0.0)
    st = BatteryState(soc=0.05)
    plan = solve_day_lp_with_costs(fan["p50"], batt, st, costs)
    return h, fan, costs, batt, st, plan


def test_no_scenarios_reduces_to_v025_rule():
    from gridpilot_simulator.engine import _dropped_child_aware_plans
    h, fan, costs, batt, st, plan = _setup()
    fan2 = fan.copy()
    fan2.iloc[[18, 19], :] = -5.0  # discharge hours below the floor -> v0.25.0 replans
    cfg = SimConfig(policy="exclusive_links", costs=costs, xlinks_dropped_child_aware=True,
                    xlinks_scenario_drop_threshold=0.5)
    a, la = _dropped_child_aware_plans({"lock": plan}, fan2, h, batt, st, costs, {}, {}, cfg)
    b, lb = _scenario_drop_plans({"lock": plan}, fan2, h, batt, st, costs, {}, {}, cfg, [])
    assert [d.discharge_mw for d in a["lock"].values()] == [d.discharge_mw for d in b["lock"].values()]


def test_flags_discharge_above_floor_when_scenarios_often_negative():
    from gridpilot_forecast.exclusive_links import _net
    h, fan, costs, batt, st, plan = _setup()
    dis = [t for t in h if _net(plan.get(t)) < -1e-9]
    assert dis, "plan should discharge in the evening peak"
    # half of the scenarios put every hour 100 EUR/MWh lower -> evening 140 becomes 40 (above floor),
    # cheap hours 20 become -80. Use scenarios that only hit the discharge hours? simpler: subtract 150.
    scen = [fan["p50"] - 150.0] * 3 + [fan["p50"]] * 3
    cfg = SimConfig(policy="exclusive_links", costs=costs, xlinks_scenario_drop_threshold=0.5)
    out, log = _scenario_drop_plans({"lock": plan}, fan, h, batt, st, costs, {}, {}, cfg, scen)
    assert log and log[0]["scenario_only_hours"], log
    for t in dis:
        assert out["lock"][t].discharge_mw < 1e-9


def test_high_threshold_leaves_plan_unchanged_when_path_above_floor():
    h, fan, costs, batt, st, plan = _setup()
    scen = [fan["p50"] - 150.0] * 3 + [fan["p50"]] * 3  # probability 0.5 on discharge hours
    cfg = SimConfig(policy="exclusive_links", costs=costs, xlinks_scenario_drop_threshold=0.6)
    out, log = _scenario_drop_plans({"lock": plan}, fan, h, batt, st, costs, {}, {}, cfg, scen)
    assert log == [] and out["lock"] is plan

"""v0.25.0: dropped-child-aware flag in SimConfig / CLI and the committed benchmark (paper only)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from gridpilot_simulator.engine import SimConfig, _dropped_child_aware_plans

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def test_default_off_and_cli_flag():
    assert SimConfig().xlinks_dropped_child_aware is False
    assert SimConfig(policy="exclusive_links", xlinks_dropped_child_aware=True).xlinks_dropped_child_aware is True
    cli = (Path(__file__).resolve().parents[1] / "src" / "gridpilot_simulator" / "cli.py").read_text()
    assert "--xlinks-dropped-child-aware" in cli


def test_helper_leaves_plans_without_expected_drops_unchanged():
    from gridpilot_backtest.costs import ExecutionCosts
    from gridpilot_core.battery import BatteryConfig, BatteryState
    from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs

    hours = pd.date_range("2026-03-10", periods=24, freq="h", tz="Europe/Berlin")
    fan = pd.DataFrame({"p10": 40.0, "p50": 60.0, "p90": 80.0}, index=hours)
    fan.iloc[[2, 3], :] = 20.0
    fan.iloc[[18, 19], :] = 140.0
    costs = ExecutionCosts(fee_eur_per_mwh=0.05, slippage_eur_per_mwh=0.0, degradation_eur_per_mwh=5.0)
    batt = BatteryConfig(degradation_eur_per_mwh=0.0)
    st = BatteryState(soc=0.05)
    plan = solve_day_lp_with_costs(fan["p50"], batt, st, costs)
    cfg = SimConfig(policy="exclusive_links", costs=costs, xlinks_dropped_child_aware=True)
    out, log = _dropped_child_aware_plans({"lock": plan}, fan, hours, batt, st, costs, {}, {}, cfg)
    assert log == [] and out["lock"] is plan


def test_benchmark_pre_declared_and_paper_only():
    sys.path.insert(0, str(SCRIPTS))
    import run_xlinks_dropped_child_sim as m

    assert m.PRE_DECLARED["primary"].startswith("previous-year window, N=0")
    assert "Paper trading only" in (SCRIPTS / "run_xlinks_dropped_child_sim.py").read_text()
    r = json.loads((BENCH / "xlinks_dropped_child_sim.json").read_text())
    assert r["paper_trading_only"] is True and r["no_real_orders"] is True
    assert r["windows"]["previous_year"][0] == "2024-11-01" and r["windows"]["reference"][0] == "2025-11-01"
    assert "CC BY 4.0" in r["attribution"]


def test_daily_csv_reproduces_primary_and_baselines():
    r = json.loads((BENCH / "xlinks_dropped_child_sim.json").read_text())
    d = pd.read_csv(BENCH / "xlinks_dropped_child_sim_daily_net.csv", index_col=0, parse_dates=True)
    prev = d[[c for c in d.columns if c.startswith("previous_year")]].dropna()
    ref = d[[c for c in d.columns if c.startswith("reference")]].dropna()
    assert len(prev) == 364 and len(ref) == 364
    p = r["daily_net_ci"]["previous_year"]["0"]["PRIMARY_ext13_dca_minus_ext13"]
    q = prev["previous_year|ext13_dca|N=0"] - prev["previous_year|ext13|N=0"]
    assert abs(q.mean() - p["mean_diff"]) < 1e-3
    # unchanged baselines reproduce v0.24.0 / v0.22.0
    assert abs(prev["previous_year|ext13|N=0"].sum() - 72239) < 1.0
    assert abs(prev["previous_year|all6|N=0"].sum() - 71857) < 1.0
    assert abs(ref["reference|ext13|N=0"].sum() - 78752) < 1.0
    # the 2025-05-10 failure is removed by the dropped-child-aware replanning
    day = pd.Timestamp("2025-05-10")
    assert abs((prev.loc[day, "previous_year|ext13|N=0"] - prev.loc[day, "previous_year|all6|N=0"]) + 87.63) < 0.02
    assert abs(prev.loc[day, "previous_year|ext13_dca|N=0"] - prev.loc[day, "previous_year|all6|N=0"]) < 0.02

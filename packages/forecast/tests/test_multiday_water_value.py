"""Unit tests for inter-day (terminal / 48-h) water values. Synthetic, no network. Paper only."""
from __future__ import annotations

import pandas as pd

from gridpilot_backtest.costs import ZERO_COSTS
from gridpilot_core.battery import BatteryConfig, BatteryState
from gridpilot_forecast.bid_curves import (
    extended_horizon_schedule,
    multiday_water_values,
    next_day_index,
)
from gridpilot_forecast.cost_aware_lp import day_lp_objective, solve_day_lp_with_costs, water_value_on_path


def _eta1(**kw) -> BatteryConfig:
    d = dict(power_mw=1.0, energy_mwh=2.0, eta_charge=1.0, eta_discharge=1.0, soc_min=0.0, soc_max=1.0,
             degradation_eur_per_mwh=0.0, initial_soc=0.0)
    d.update(kw)
    return BatteryConfig(**d)


def test_terminal_value_zero_is_backward_compatible():
    cfg = _eta1(initial_soc=0.5)
    idx = pd.date_range("2026-01-05", periods=4, freq="h", tz="Europe/Berlin")
    px = pd.Series([30.0, 90.0, 20.0, 120.0], index=idx)
    a = solve_day_lp_with_costs(px, cfg, BatteryState(soc=0.5), ZERO_COSTS)
    b = solve_day_lp_with_costs(px, cfg, BatteryState(soc=0.5), ZERO_COSTS, terminal_value_eur_mwh=0.0)
    assert all(abs(a[t].charge_mw - b[t].charge_mw) < 1e-9 and abs(a[t].discharge_mw - b[t].discharge_mw) < 1e-9 for t in idx)


def test_terminal_value_keeps_energy_and_last_hour_water_value():
    """At 50 €/MWh in every hour, a 60 €/MWh terminal value means: fill up and keep it."""
    cfg = _eta1(initial_soc=0.0)
    idx = pd.date_range("2026-01-05", periods=3, freq="h", tz="Europe/Berlin")
    px = pd.Series([50.0, 50.0, 50.0], index=idx)
    plan = solve_day_lp_with_costs(px, cfg, BatteryState(soc=0.0), ZERO_COSTS, terminal_value_eur_mwh=60.0)
    assert abs(sum(plan[t].charge_mw for t in idx) - 2.0) < 1e-6
    assert sum(plan[t].discharge_mw for t in idx) < 1e-9
    # objective = -(cash + tv * E_end) = -(-100 + 120) = -20
    f = day_lp_objective(px, cfg, 0.0, ZERO_COSTS, terminal_value_eur_mwh=60.0, throughput_penalty=0.0)
    assert abs(f - (-20.0)) < 1e-6
    wv = water_value_on_path(px, cfg, 0.0, ZERO_COSTS, terminal_value_eur_mwh=60.0)
    assert abs(float(wv.iloc[-1]) - 60.0) < 1e-9


def test_next_day_index_handles_dst():
    spring = pd.date_range("2026-03-28", periods=24, freq="h", tz="Europe/Berlin")
    assert len(next_day_index(spring)) == 23
    autumn = pd.date_range("2026-10-24", periods=24, freq="h", tz="Europe/Berlin")
    nxt = next_day_index(autumn)
    assert len(nxt) == 25 and nxt[0] == pd.Timestamp("2026-10-25", tz="Europe/Berlin")
    on_dst = pd.date_range("2026-10-25", periods=25, freq="h", tz="Europe/Berlin")  # 25-h day itself
    after = next_day_index(on_dst)
    assert len(after) == 24 and after[0] == pd.Timestamp("2026-10-26", tz="Europe/Berlin")
    assert not after.isin(on_dst).any()


def test_48h_lock_holds_energy_for_next_morning_peak():
    """Day D: cheap night, flat afternoon; proxy D+1 opens with a 200 €/MWh hour.
    The 24-h lock sells into the 60 €/MWh afternoon; the 48-h lock keeps the energy."""
    cfg = _eta1(initial_soc=0.0)
    d = pd.date_range("2026-01-05", periods=4, freq="h", tz="Europe/Berlin")
    n = pd.date_range("2026-01-06", periods=4, freq="h", tz="Europe/Berlin")
    p50 = pd.Series([10.0, 10.0, 60.0, 60.0], index=d)
    nxt = pd.Series([200.0, 200.0, 10.0, 10.0], index=n)
    lock24 = solve_day_lp_with_costs(p50, cfg, BatteryState(soc=0.0), ZERO_COSTS)
    lock48 = extended_horizon_schedule(p50, nxt, cfg, 0.0, ZERO_COSTS)
    assert set(lock48) == set(d)
    assert sum(lock24[t].discharge_mw for t in d) > 1.9
    assert sum(lock48[t].discharge_mw for t in d) < 1e-9
    wv48 = multiday_water_values(p50, nxt, cfg, 0.0, ZERO_COSTS)
    wv24 = water_value_on_path(p50, cfg, 0.0, ZERO_COSTS)
    assert list(wv48.index) == list(d)
    assert float(wv48.iloc[-1]) > 150.0 and abs(float(wv24.iloc[-1])) < 1e-9

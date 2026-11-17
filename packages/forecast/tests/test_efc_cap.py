import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in ("packages/forecast/src", "packages/core/src", "packages/backtest/src", "packages/forecast/scripts"):
    sys.path.insert(0, str(ROOT / p))

from gridpilot_backtest.costs import get_cost_preset  # noqa: E402
from gridpilot_core.battery import BatteryConfig, BatteryState  # noqa: E402
from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs  # noqa: E402
from gridpilot_forecast.degradation import EfcBudget  # noqa: E402


def _two_peak_day(seed=0):
    idx = pd.date_range("2026-03-02", periods=24, freq="h", tz="Europe/Berlin")
    rng = np.random.default_rng(seed)
    base = np.r_[np.full(6, 40.0), np.full(6, 110.0), np.full(6, 30.0), np.full(6, 150.0)]
    return pd.Series(base + rng.normal(0, 3, 24), index=idx)


def _throughput(plan):
    return sum(d.charge_mw + d.discharge_mw for d in plan.values())


def test_lp_throughput_cap_binds_and_none_is_unchanged():
    px, bat, costs = _two_peak_day(), BatteryConfig(), get_cost_preset("sourced")
    free = solve_day_lp_with_costs(px, bat, BatteryState(soc=bat.initial_soc), costs)
    same = solve_day_lp_with_costs(px, bat, BatteryState(soc=bat.initial_soc), costs, max_throughput_mwh=None)
    assert [d.charge_mw for d in free.values()] == [d.charge_mw for d in same.values()]
    assert _throughput(free) > 2 * 2 * bat.energy_mwh * 0.5  # two cycles uncapped
    cap = 2.0 * bat.energy_mwh * 1.0  # 1 EFC
    capped = solve_day_lp_with_costs(px, bat, BatteryState(soc=bat.initial_soc), costs, max_throughput_mwh=cap)
    assert _throughput(capped) <= cap + 1e-6
    zero = solve_day_lp_with_costs(px, bat, BatteryState(soc=bat.initial_soc), costs, max_throughput_mwh=-1.0)
    assert _throughput(zero) == pytest.approx(0.0, abs=1e-9)


def test_budget_modes_accounting():
    flat = EfcBudget(annual_efc=365, mode="flat")
    assert flat.allowance_efc() == pytest.approx(1.0)
    flat.record(0.2)
    assert flat.allowance_efc() == pytest.approx(1.0)  # unused allowance is lost
    bank = EfcBudget(annual_efc=365, mode="bank", daily_max_efc=2.0)
    assert bank.allowance_efc() == pytest.approx(1.0)
    bank.record(0.2)
    assert bank.allowance_efc() == pytest.approx(1.8)
    bank.record(0.0); bank.record(0.0)
    assert bank.allowance_efc() == pytest.approx(2.0)  # daily max binds
    sh = EfcBudget(annual_efc=365, mode="shadow", lambda_max=10, bank_ref_efc=10)
    assert sh.extra_wear_eur_per_mwh() == pytest.approx(10.0)  # empty bank -> dear cycles
    for _ in range(5):
        sh.record(0.0)
    assert sh.extra_wear_eur_per_mwh() == pytest.approx(5.0)
    assert EfcBudget(mode="bank").extra_wear_eur_per_mwh() == 0.0
    with pytest.raises(ValueError):
        EfcBudget(mode="nope")


def test_year_run_capped_matches_uncapped_and_respects_budget():
    from run_degradation_sweep import year_run
    from run_efc_cap import year_run_capped

    idx = pd.date_range("2026-03-02", periods=24 * 6, freq="h", tz="Europe/Berlin")
    rng = np.random.default_rng(1)
    base = np.tile(np.r_[np.full(6, 40.0), np.full(6, 110.0), np.full(6, 30.0), np.full(6, 150.0)], 6)
    px = pd.Series(base + rng.normal(0, 3, len(idx)), index=idx)
    days = [(d, px[px.index.date == d.date()]) for d in pd.to_datetime(sorted(set(idx.date)))]
    p50s = {d: s for d, s in days}
    bat, costs = BatteryConfig(), get_cost_preset("sourced")
    ref, thr_ref = year_run(days, p50s, bat, costs, 1.63)
    ser, thr, _ = year_run_capped(days, p50s, bat, costs, 1.63, None)
    assert ser.sum() == pytest.approx(ref.sum()) and thr == pytest.approx(thr_ref)
    for mode in ("flat", "bank", "shadow"):
        b = EfcBudget(annual_efc=365, mode=mode)
        s2, thr2, efc = year_run_capped(days, p50s, bat, costs, 1.63, b)
        assert efc.sum() <= len(days) * 1.0 + 1e-6
        assert thr2 <= thr_ref + 1e-6
        assert s2.sum() <= ref.sum() + 1e-6

"""Warranty contract variants (v0.10.0): nameplate-discharge basis, annual reset, LP discharge cap."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in ("packages/forecast/src", "packages/core/src", "packages/backtest/src"):
    sys.path.insert(0, str(ROOT / p))

from gridpilot_backtest.costs import get_cost_preset  # noqa: E402
from gridpilot_core.battery import BatteryConfig, BatteryState  # noqa: E402
from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs  # noqa: E402
from gridpilot_forecast.degradation import EfcBudget, lp_caps, warranty_units  # noqa: E402


def _two_peak_day():
    idx = pd.date_range("2026-03-02", periods=24, freq="h", tz="Europe/Berlin")
    base = np.r_[np.full(6, 40.0), np.full(6, 110.0), np.full(6, 30.0), np.full(6, 150.0)]
    return pd.Series(base, index=idx)


def test_warranty_units_bases():
    assert warranty_units(2.0, 1.8, 2.0) == pytest.approx(0.95)                       # (in+out)/(2E)
    assert warranty_units(2.0, 1.8, 1.4, 2.0, basis="nameplate_discharge") == pytest.approx(0.9)  # out / nameplate
    assert warranty_units(2.0, 1.8, 1.4) == pytest.approx(3.8 / 2.8)                  # faded battery uses EFC faster
    with pytest.raises(ValueError):
        warranty_units(1, 1, 1, basis="kwh")


def test_lp_caps_by_basis_and_defaults_unchanged():
    b = EfcBudget(annual_efc=365, mode="bank")
    assert lp_caps(b, 1.4, 2.0) == {"max_throughput_mwh": pytest.approx(2.8)}
    n = EfcBudget(annual_efc=365, mode="bank", basis="nameplate_discharge")
    assert lp_caps(n, 1.4, 2.0) == {"max_discharge_mwh": pytest.approx(2.0)}
    assert lp_caps(None, 2.0) == {}
    with pytest.raises(ValueError):
        EfcBudget(basis="nope")
    with pytest.raises(ValueError):
        EfcBudget(reset="monthly")


def test_annual_reset_clears_the_bank_and_none_keeps_it():
    keep = EfcBudget(annual_efc=4, days_per_year=4, mode="bank", daily_max_efc=10)
    reset = EfcBudget(annual_efc=4, days_per_year=4, mode="bank", daily_max_efc=10, reset="annual")
    for b in (keep, reset):
        for _ in range(4):
            b.record(0.0)                      # a whole unused year
    assert keep.allowance_efc() == pytest.approx(5.0)   # 4 banked + today
    assert reset.allowance_efc() == pytest.approx(1.0)  # lost at the anniversary
    sh = EfcBudget(annual_efc=4, days_per_year=4, mode="shadow", lambda_max=5, bank_ref_efc=2, reset="annual")
    for _ in range(4):
        sh.record(0.0)
    assert sh.extra_wear_eur_per_mwh() == pytest.approx(5.0)  # empty bank again on day 1 of year 2
    keep.start_warranty_year()                                # explicit call is a no-op without reset
    assert keep.allowance_efc() == pytest.approx(5.0)


def test_lp_discharge_cap_binds_and_none_is_unchanged():
    px, bat, costs = _two_peak_day(), BatteryConfig(), get_cost_preset("sourced")
    st = BatteryState(soc=bat.initial_soc)
    free = solve_day_lp_with_costs(px, bat, st, costs)
    same = solve_day_lp_with_costs(px, bat, st, costs, max_discharge_mwh=None)
    assert [d.discharge_mw for d in free.values()] == [d.discharge_mw for d in same.values()]
    assert sum(d.discharge_mw for d in free.values()) > 2.0
    capped = solve_day_lp_with_costs(px, bat, st, costs, max_discharge_mwh=1.0)
    assert sum(d.discharge_mw for d in capped.values()) <= 1.0 + 1e-6

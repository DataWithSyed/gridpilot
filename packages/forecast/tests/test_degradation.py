import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in ("packages/forecast/src", "packages/core/src", "packages/backtest/src", "packages/forecast/scripts"):
    sys.path.insert(0, str(ROOT / p))

from gridpilot_backtest.costs import get_cost_preset  # noqa: E402
from gridpilot_core.battery import BatteryConfig  # noqa: E402
from gridpilot_forecast.degradation import (  # noqa: E402
    FadeModel,
    cabinet_cost_eur_per_kwh,
    interp_by_soh,
    lifecycle,
    physics_wear_addend,
)


def test_fade_model_hits_eol_at_nrel_lifetime():
    f = FadeModel.from_lifetime(life_years=15, efc_per_year=365, eol_soh=0.8, cycle_share=0.5)
    assert f.soh(15 * 365, 15) == pytest.approx(0.8)
    assert f.cycle_fade_per_efc * 15 * 365 == pytest.approx(0.1)


def test_physics_addend_scales_with_cycle_share_and_cost():
    cab = cabinet_cost_eur_per_kwh()
    assert cab == pytest.approx(210 * 0.92 / 1.0824)
    a = physics_wear_addend(FadeModel.from_lifetime(cycle_share=0.5), cab)
    b = physics_wear_addend(FadeModel.from_lifetime(cycle_share=0.25), cab)
    assert a == pytest.approx(2 * b)
    assert 1.0 < a < 2.5


def test_interp_and_lifecycle_monotone():
    f = FadeModel.from_lifetime()
    grid = [1.0, 0.9, 0.8, 0.7]
    assert interp_by_soh(grid, [100, 90, 80, 70], 0.85) == pytest.approx(85)
    heavy = lifecycle(grid, [100, 90, 80, 70], [700, 700, 700, 700], f, horizon_years=10)
    light = lifecycle(grid, [100, 90, 80, 70], [100, 100, 100, 100], f, horizon_years=10)
    assert heavy["soh_end"] < light["soh_end"]
    assert heavy["npv_eur"] < light["npv_eur"]  # same year-1 cash, more fade -> lower NPV
    assert len(heavy["years"]) == 10 and heavy["years"][0]["soh_start"] == 1.0


def test_year_run_higher_wear_cycles_less():
    from run_degradation_sweep import year_run

    idx = pd.date_range("2026-03-02", periods=72, freq="h", tz="Europe/Berlin")
    rng = np.random.default_rng(0)
    base = np.tile(np.r_[np.full(6, 40.0), np.full(6, 110.0), np.full(6, 30.0), np.full(6, 150.0)], 3)
    px = pd.Series(base + rng.normal(0, 3, 72), index=idx)
    days = [(d, px[px.index.date == d.date()]) for d in pd.to_datetime(sorted(set(idx.date)))]
    p50s = {d: s for d, s in days}
    costs = get_cost_preset("sourced")
    lo, thr_lo = year_run(days, p50s, BatteryConfig(), costs, 0.0)
    hi, thr_hi = year_run(days, p50s, BatteryConfig(), costs, 40.0)
    assert thr_hi <= thr_lo
    assert lo.sum() >= hi.sum() - 1e-6

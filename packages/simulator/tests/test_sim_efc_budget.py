"""Simulator v0.10.0: warranty budget wiring, plan carry-over, projected SoC, rolling forecast + warm-up."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_simulator.engine import SimConfig, run_simulation
from gridpilot_simulator.scenarios import Scenario, load_scenario


def _two_peak_scenario(days=8, warmup_days=0):
    idx = pd.date_range("2026-03-02", periods=24 * (days + warmup_days), freq="h", tz="Europe/Berlin")
    hod = np.r_[np.full(6, 40.0), np.full(6, 120.0), np.full(6, 30.0), np.full(6, 160.0)]
    px = pd.Series(np.tile(hod, days + warmup_days), index=idx)
    hist = px.iloc[: 24 * warmup_days] if warmup_days else None
    return Scenario(name="two_peak", kind="synthetic", prices=px.iloc[24 * warmup_days:],
                    description="SYNTHETIC two-peak test days", history=hist)


def _daily_efc(actions):
    day = pd.to_datetime(actions["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date
    return ((actions["grid_in_mwh"] + actions["grid_out_mwh"]) / 4.0).groupby(day.to_numpy()).sum()


def test_afternoon_hours_are_traded_after_gate_closure():
    r = run_simulation(_two_peak_scenario(), SimConfig())
    a = r["actions"]
    hour = pd.to_datetime(a["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.hour
    # the 18:00-23:00 peak lies after the 12:00 gate closure; before v0.10.0 it was never traded
    assert a.loc[hour >= 18, "grid_out_mwh"].sum() > 1.0


def test_bank_budget_caps_daily_units_and_records_allocation():
    scen = _two_peak_scenario(days=10)
    free = run_simulation(scen, SimConfig())
    capped = run_simulation(scen, SimConfig(efc_budget="bank", warranty_units_per_year=0.5 * 365))
    assert _daily_efc(free["actions"]).max() > 1.2               # two swings a day uncapped
    wb = capped["warranty_budget"]
    assert wb["mode"] == "bank" and wb["scheduled_days"] >= 8
    assert wb["units_used"] <= 0.5 * wb["scheduled_days"] + 1e-6 + 0.5  # within the pro-rata bank (+ today's share)
    assert _daily_efc(capped["actions"]).iloc[2:].max() <= 1.0 + 1e-6
    assert free["warranty_budget"] is None


def test_budget_refuses_policies_it_cannot_enforce():
    with pytest.raises(ValueError):
        SimConfig(policy="quantile_bids", efc_budget="bank")
    with pytest.raises(ValueError):
        SimConfig(efc_budget="monthly")
    SimConfig(policy="cost_aware", efc_budget="shadow", warranty_basis="nameplate_discharge", warranty_reset="annual")


def test_rolling_forecast_uses_warmup_history_without_trading_it():
    scen = _two_peak_scenario(days=4, warmup_days=10)
    r = run_simulation(scen, SimConfig(forecast="rolling90"))
    assert r["n_ticks"] == 4 * 24                                  # warm-up hours are not ticks
    assert r["scenario"]["warmup_history_hours"] == 240
    first = next(e for e in r["events"] if e["type"] == "gate_closure")
    assert first["forecast_p50_mean"] == pytest.approx(87.5)      # learned from the warm-up days


def test_default_synthetic_run_still_paper_only_and_deterministic():
    s = load_scenario("normal", seed=0, days=4)
    a = run_simulation(s, SimConfig(seed=0))
    b = run_simulation(s, SimConfig(seed=0, project_soc=True))
    assert a["pnl"]["ml_net_eur"] == pytest.approx(b["pnl"]["ml_net_eur"])
    assert a["paper_trading_only"] and a["no_real_orders"]

"""Simulator v0.12.0: published information set, DST-safe delivery days, ML gate forecaster (paper only)."""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
import pytest

from gridpilot_forecast.gate_forecast import MLGateForecaster, delivery_start_for_gate, published_history
from gridpilot_simulator.clock import gate_closure_for
from gridpilot_simulator.engine import SimConfig, run_simulation
from gridpilot_simulator.scenarios import Scenario

BERLIN = "Europe/Berlin"


def _prices(start: str, days: int) -> pd.Series:
    idx = pd.date_range(pd.Timestamp(start, tz=BERLIN), pd.Timestamp(start, tz=BERLIN) + pd.Timedelta(days=days),
                        freq="h", inclusive="left")
    hod = np.asarray(idx.hour, float)
    return pd.Series(60 + 40 * np.sin((hod - 6) / 24 * 2 * np.pi), index=idx)


@pytest.mark.parametrize("gate, start", [
    ("2026-03-28 12:00", "2026-03-29 00:00+01:00"),   # D = spring-forward day (23 h)
    ("2026-03-29 12:00", "2026-03-30 00:00+02:00"),   # gate on the 23-h day: old code gave 01:00
    ("2026-10-25 12:00", "2026-10-26 00:00+01:00"),   # gate on the 25-h day: old code gave 23:00 of D-1
])
def test_delivery_start_is_calendar_midnight_across_dst(gate, start):
    assert delivery_start_for_gate(pd.Timestamp(gate, tz=BERLIN)) == pd.Timestamp(start).tz_convert(BERLIN)


def test_gate_closure_is_noon_on_calendar_d_minus_1():
    for d, g in (("2026-03-30 05:00", "2026-03-29 12:00"), ("2026-10-26 00:00", "2026-10-25 12:00"),
                 ("2026-03-29 03:00", "2026-03-28 12:00")):
        got = gate_closure_for(pd.Timestamp(d, tz=BERLIN))
        assert got == pd.Timestamp(g, tz=BERLIN) and got.hour == 12


def test_published_history_never_reaches_delivery_day():
    px = _prices("2026-03-01", 10)
    gate = pd.Timestamp("2026-03-05 12:00", tz=BERLIN)
    strict = published_history(px, gate, "strict")
    pub = published_history(px, gate, "published")
    assert strict.index.max() == pd.Timestamp("2026-03-05 11:00", tz=BERLIN)
    assert pub.index.max() == pd.Timestamp("2026-03-05 23:00", tz=BERLIN)      # whole D-1 (public since D-2 ~12:45)
    assert (pub.index < pd.Timestamp("2026-03-06", tz=BERLIN)).all()
    with pytest.raises(ValueError):
        published_history(px, gate, "oracle")


def _check_fan(fan, hours):
    assert list(fan.columns) == ["p10", "p50", "p90"] and len(fan) == len(hours)
    assert (fan.p10 <= fan.p50).all() and (fan.p50 <= fan.p90).all()
    assert np.isfinite(fan.to_numpy()).all()


def test_ml_gate_forecaster_guards_look_ahead_and_orders_fan():
    px = _prices("2026-01-01", 12) + np.random.default_rng(0).normal(0, 5, 12 * 24)
    fc = MLGateForecaster(fundamentals=None)
    hours = pd.date_range("2026-01-10", periods=24, freq="h", tz=BERLIN)
    with pytest.raises(AssertionError):
        fc.fan(px, hours)                                 # history contains the delivery day
    _check_fan(fc.fan(px[px.index < hours[0]], hours), hours)   # short history: warm-up fallback path
    assert fc.fan(px, pd.DatetimeIndex([], tz=BERLIN)).empty


@pytest.mark.skipif(os.environ.get("GRIDPILOT_RUN_SLOW") != "1", reason="fits the ML ensemble (~1-3 min); set GRIDPILOT_RUN_SLOW=1")
def test_ml_gate_forecaster_fitted_fan():
    px = _prices("2026-01-01", 40) + np.random.default_rng(0).normal(0, 5, 40 * 24)
    fc = MLGateForecaster(fundamentals=None, lookback_days=21)
    hours = pd.date_range("2026-02-10", periods=24, freq="h", tz=BERLIN)
    _check_fan(fc.fan(px, hours), hours)


def test_ml_forecast_requires_published_info_set():
    with pytest.raises(ValueError):
        SimConfig(forecast="ml", info_set="strict")
    with pytest.raises(ValueError):
        SimConfig(info_set="everything")


def test_simulator_plans_23_and_25_hour_days():
    px = _prices("2026-03-25", 9)                         # spans the 2026-03-29 spring-forward day
    r = run_simulation(Scenario(name="dst", kind="synthetic", prices=px, description="SYNTHETIC DST test"),
                       SimConfig(forecast="climatology", info_set="published"))
    fc = r["forecasts"]
    assert len(fc["2026-03-29"]["index"]) == 23
    assert len(fc["2026-03-30"]["index"]) == 24 and fc["2026-03-30"]["index"][0].startswith("2026-03-30 00:00")
    assert r["info_set"] == "published"
    assert r["risk"]["killed"] is False and r["risk"]["net_drawdown_breached"] is False
    px2 = _prices("2026-10-22", 7)                        # spans the 2026-10-25 fall-back day
    r2 = run_simulation(Scenario(name="dst2", kind="synthetic", prices=px2, description="SYNTHETIC DST test"),
                        SimConfig())
    assert len(r2["forecasts"]["2026-10-25"]["index"]) == 25

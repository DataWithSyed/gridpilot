"""v0.30.0: causal forecast correction in the main paper simulator (synthetic test data)."""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from gridpilot_forecast.forecast_correction import ForecastCorrector
from gridpilot_simulator.engine import SimConfig, run_simulation
from gridpilot_simulator.scenarios import Scenario


def day_index(day):
    a = pd.Timestamp(day, tz="Europe/Berlin")
    b = (pd.Timestamp(day) + pd.Timedelta(days=1)).tz_localize("Europe/Berlin")
    return pd.date_range(a, b, freq="h", inclusive="left")


def pattern(idx):
    h = idx.tz_convert("Europe/Berlin").hour.to_numpy()
    return np.where(h < 12, -20.0, 40.0)


def seeded(mode="hourly", start="2026-03-27", n=3, weight=1.0):
    c = ForecastCorrector(mode, lookback_days=6, min_days=2, weight=weight)
    prices = []
    for i in range(n):
        d = (pd.Timestamp(start) + pd.Timedelta(days=i)).strftime("%Y-%m-%d")
        idx = day_index(d)
        f = pd.Series(100.0, index=idx)
        c.record(d, f)
        prices.append(f + pattern(idx))
    return c, pd.concat(prices)


def fan_for(day):
    idx = day_index(day)
    return pd.DataFrame({"p10": 80.0, "p50": 100.0, "p90": 130.0}, index=idx)


@pytest.mark.parametrize("target", ["2026-03-29", "2026-03-30"])
def test_hourly_correction_across_dst_preserves_fan_width(target):
    c, p = seeded()
    f = fan_for(target)
    out = c.correct(target, f, p)
    assert np.allclose(out.p50 - f.p50, pattern(f.index))
    assert np.allclose(out.p90 - out.p50, 30.0)
    assert np.allclose(out.p50 - out.p10, 20.0)
    assert (f.p50 == 100.0).all()


def test_autumn_repeated_hour():
    c, p = seeded(start="2026-10-24", n=2)
    out = c.correct("2026-10-26", fan_for("2026-10-26"), p)
    assert c.log[-1]["n_days"] == 2
    assert np.allclose(out.p50 - 100.0, pattern(out.index))


def test_shape_and_level_modes():
    f = fan_for("2026-03-30")
    c, p = seeded("shape")
    s = c.correct("2026-03-30", f, p)
    assert s.p50.mean() == pytest.approx(f.p50.mean())
    assert s.p50.max() - s.p50.min() == pytest.approx(60.0)
    c, p = seeded("level")
    lv = c.correct("2026-03-30", f, p)
    # 29 March has only 23 hours; the missing morning hour changes that day's mean error.
    expected = 100.0 + (10.0 + 10.0 + (-20.0 * 11 + 40.0 * 12) / 23) / 3
    assert np.allclose(lv.p50, expected)


def test_future_and_partial_days_are_ignored():
    c, p = seeded()
    f = fan_for("2026-03-29")
    changed = p.copy()
    changed.loc[changed.index >= pd.Timestamp("2026-03-29", tz="Europe/Berlin")] += 10000
    a = c.correct("2026-03-29", f, changed)
    assert c.log[-1]["n_days"] == 2
    assert c.log[-1]["last_scored_day"] == "2026-03-28"
    assert np.allclose(a.p50 - 100, pattern(a.index))

    c, p = seeded()
    p = p.iloc[:-1]  # last day incomplete
    c.correct("2026-03-30", fan_for("2026-03-30"), p)
    assert c.log[-1]["n_days"] == 2
    assert c.log[-1]["last_scored_day"] == "2026-03-28"


def test_warmup_weight_and_lookback():
    f = fan_for("2026-03-30")
    c, p = seeded(n=1)
    assert c.correct("2026-03-28", f, p) is f
    c, p = seeded(weight=0.0)
    assert c.correct("2026-03-30", f, p) is f
    c, p = seeded(weight=0.5)
    assert np.allclose(c.correct("2026-03-30", f, p).p50 - 100, .5 * pattern(f.index))
    c, p = seeded()
    old = fan_for("2026-04-10")
    assert c.correct("2026-04-10", old, p) is old


@pytest.mark.parametrize("kw", [
    {"forecast_correction": "bad"},
    {"forecast_correction": "hourly", "forecast_correction_days": 0},
    {"forecast_correction": "hourly", "forecast_correction_days": 5},
    {"forecast_correction_weight": 1.5},
    {"forecast_correction_weight": float("nan")},
    {"forecast_correction_history": {"2026-01-01": pd.DataFrame({"p50": [1.0]})}},
])
def test_invalid_configuration(kw):
    with pytest.raises(ValueError):
        SimConfig(**kw)


def market(days=9):
    idx = pd.date_range("2026-03-05", periods=24 * days, freq="h", tz="Europe/Berlin")
    h = idx.hour.to_numpy()
    actual = pd.Series(100.0 + np.where((h >= 17) & (h < 20), 120.0, 0.0)
                       - np.where((h >= 2) & (h < 5), 80.0, 0.0), index=idx)
    flat = pd.Series(100.0 + np.sin(h / 24 * 2 * np.pi) * 5, index=idx)
    fans = {}
    for d in sorted(set(idx.strftime("%Y-%m-%d"))):
        m = idx.strftime("%Y-%m-%d") == d
        fans[d] = pd.DataFrame({"p10": flat[m] - 10, "p50": flat[m], "p90": flat[m] + 10})
    return Scenario(name="test", kind="synthetic", prices=actual, description="SYNTHETIC test"), fans


@pytest.mark.parametrize("policy", ["cost_aware", "exclusive_links"])
def test_simulator_uses_corrected_forecasts(policy):
    sc, fans = market()
    kw = {} if policy == "cost_aware" else {"xlinks_candidates": "all6"}
    base_cfg = SimConfig(policy=policy, forecast="precomputed", info_set="published",
                         precomputed_fans=fans, **kw)
    base = run_simulation(sc, base_cfg)
    zero = run_simulation(sc, replace(base_cfg, forecast_correction="hourly",
                                      forecast_correction_min_days=3, forecast_correction_weight=0.0))
    cor = run_simulation(sc, replace(base_cfg, forecast_correction="hourly", forecast_correction_min_days=3))
    assert base["forecast_correction"] is None
    assert zero["forecasts"] == base["forecasts"]
    assert zero["pnl"] == base["pnl"]
    log = cor["forecast_correction"]["log"]
    assert any(e["applied"] for e in log)
    for e in log:
        if e["last_scored_day"]:
            assert e["last_scored_day"] < e["delivery_day"]
    last = log[-1]["delivery_day"]
    # Learning stays relative to the original forecast: the correction does not shrink over time.
    assert np.max(cor["forecasts"][last]["p50"]) == pytest.approx(220.0)
    assert cor["pnl"]["ml_net_eur"] > base["pnl"]["ml_net_eur"]
    assert cor["paper_trading_only"] and cor["no_real_orders"]


def test_future_prices_do_not_change_earlier_forecasts_strict():
    sc, fans = market()
    cfg = SimConfig(forecast="precomputed", info_set="strict", precomputed_fans=fans,
                    forecast_correction="hourly", forecast_correction_min_days=2)
    a = run_simulation(sc, cfg)
    cut = pd.Timestamp("2026-03-10 12:00", tz="Europe/Berlin")
    p = sc.prices.copy()
    p.loc[p.index >= cut] += 500.0
    b = run_simulation(replace(sc, prices=p), cfg)
    for d in a["forecasts"]:
        if d <= "2026-03-11":
            assert a["forecasts"][d]["p50"] == pytest.approx(b["forecasts"][d]["p50"])


def test_warm_start_history():
    sc, fans = market(days=3)
    history = {}
    for d in ["2026-03-03", "2026-03-04"]:
        idx = day_index(d)
        history[d] = pd.DataFrame({"p50": 50.0, "actual": 60.0}, index=idx)
    cfg = SimConfig(forecast="precomputed", info_set="published", precomputed_fans=fans,
                    forecast_correction="hourly", forecast_correction_min_days=2,
                    forecast_correction_history=history)
    r = run_simulation(sc, cfg)
    first = r["forecast_correction"]["log"][0]
    assert first["applied"] and first["n_days"] == 2
    d = first["delivery_day"]
    assert np.allclose(np.array(r["forecasts"][d]["p50"]) - fans[d]["p50"].to_numpy(), 10.0)

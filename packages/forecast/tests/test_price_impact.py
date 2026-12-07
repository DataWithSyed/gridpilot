"""v0.19.0: own-volume price impact proxy and impact-aware Exclusive Links clearing (paper only)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.strategy import Decision
from gridpilot_forecast.exclusive_links import build_exclusive_links, clear_exclusive_links, impacted_prices
from gridpilot_forecast.price_impact import impact_cost, per_unit_impact, residual_load_forecast, within_day_slope

HOURS = pd.date_range("2026-03-10", periods=24, freq="h", tz="Europe/Berlin")
COSTS = ExecutionCosts(fee_eur_per_mwh=0.05, slippage_eur_per_mwh=0.0, degradation_eur_per_mwh=5.0)


def _cycle(ch_hours, dis_hours, ch=1.0, dis=0.9):
    p = {t: Decision() for t in HOURS}
    for h in ch_hours:
        p[HOURS[h]] = Decision(charge_mw=ch)
    for h in dis_hours:
        p[HOURS[h]] = Decision(discharge_mw=dis)
    return p


def test_within_day_slope_recovers_known_slope_despite_day_level_shifts():
    idx = pd.date_range("2025-01-01", periods=24 * 60, freq="h", tz="Europe/Berlin")
    rng = np.random.default_rng(0)
    x = pd.Series(30000 + 8000 * rng.standard_normal(len(idx)), index=idx)
    day_level = pd.Series(np.repeat(rng.normal(0, 60, 60), 24), index=idx)  # large day-to-day shifts
    p = 0.004 * x + day_level + rng.normal(0, 2.0, len(idx))
    r = within_day_slope(p, x)
    assert r["slope_eur_mwh_per_mw"] == pytest.approx(0.004, rel=0.02)
    assert r["slope_eur_mwh_per_gw"] == pytest.approx(4.0, rel=0.02)
    assert r["days"] == 60 and r["within_r2"] > 0.9


def test_residual_load_and_impact_cost_identity():
    f = pd.DataFrame({"load_fc": [50.0], "solar_fc": [10.0], "wind_onshore_fc": [15.0], "wind_offshore_fc": [5.0]})
    assert residual_load_forecast(f).iloc[0] == 20.0
    p = np.array([30.0, 40.0, 120.0, 150.0])
    gin, gout = np.array([1.0, 1.0, 0.0, 0.0]), np.array([0.0, 0.0, 0.9, 0.9])
    k = per_unit_impact(0.004, 1000.0)
    q = gin - gout
    taker = float(np.sum(p * (gout - gin)))
    impacted = float(np.sum((p + k * q) * (gout - gin)))
    assert taker - impacted == pytest.approx(impact_cost(gin, gout, k))
    with pytest.raises(ValueError):
        per_unit_impact(-1.0, 10.0)


def test_impacted_prices_lift_buys_depress_sells_and_k0_is_price_taker():
    fam = build_exclusive_links({"lock": _cycle((2, 3), (18, 19))}, HOURS, COSTS)
    alt = fam.alternatives[0]
    px = pd.Series(80.0, index=HOURS)
    pa = impacted_prices(alt, px, 4.0)
    assert pa.iloc[2] == pytest.approx(84.0) and pa.iloc[18] == pytest.approx(80.0 - 3.6)
    assert pa.iloc[10] == 80.0
    pd.testing.assert_series_equal(impacted_prices(alt, px, 0.0), px)
    r0 = clear_exclusive_links(fam, px)
    r00 = clear_exclusive_links(fam, px, impact_eur_mwh_per_mw=0.0)
    assert r0["chosen"] == r00["chosen"] and r0["accepted_surplus"] == r00["accepted_surplus"]


def test_impact_lowers_value_by_k_sum_q2_and_can_flip_the_choice():
    big = _cycle((1, 2, 3, 4), (16, 17, 18, 19), ch=1.0, dis=0.9)  # 2 cycles worth of throughput
    small = _cycle((3,), (18,), ch=1.0, dis=0.9)
    fam = build_exclusive_links({"lock": big, "small": small}, HOURS, COSTS, margin_mult=1.0)
    px = pd.Series(80.0, index=HOURS)
    px.iloc[[1, 2, 3, 4]] = [40.0, 35.0, 20.0, 38.0]
    px.iloc[[16, 17, 18, 19]] = [140.0, 150.0, 190.0, 145.0]
    r0 = clear_exclusive_links(fam, px)
    assert r0["chosen"] == "lock"  # price taker: the bigger cycle earns more
    k = 60.0  # flip point ~46 EUR/MWh per MW: (391.1 - 141.4) / (7.24 - 1.81)
    rk = clear_exclusive_links(fam, px, impact_eur_mwh_per_mw=k)
    v0, vk = r0["per_alt"]["lock"]["value_all_children"], rk["per_alt"]["lock"]["value_all_children"]
    assert v0 - vk == pytest.approx(k * (4 * 1.0 ** 2 + 4 * 0.9 ** 2))
    assert rk["chosen"] == "small"  # own impact compresses the big cycle's spread more
    huge = clear_exclusive_links(fam, px, impact_eur_mwh_per_mw=500.0)
    assert huge["chosen"] is None  # nothing is worth executing once the spread is eaten
    with pytest.raises(ValueError):
        clear_exclusive_links(fam, px, impact_eur_mwh_per_mw=-1.0)

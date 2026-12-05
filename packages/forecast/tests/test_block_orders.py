"""v0.17.0: SDAC linked block family for the locked schedule (paper only, no orders)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.strategy import Decision
from gridpilot_forecast.block_orders import (
    BlockOrder,
    apply_outcome,
    build_spread_family,
    clear_linked_pair,
    sdac_min_price,
)

HOURS = pd.date_range("2026-03-10", periods=24, freq="h", tz="Europe/Berlin")
COSTS = ExecutionCosts(fee_eur_per_mwh=0.05, slippage_eur_per_mwh=0.0, degradation_eur_per_mwh=5.0)


def _plan():
    p = {t: Decision() for t in HOURS}
    for h in (2, 3):
        p[HOURS[h]] = Decision(charge_mw=1.0)
    for h in (18, 19):
        p[HOURS[h]] = Decision(discharge_mw=0.9)
    p[HOURS[10]] = Decision(charge_mw=0.6, discharge_mw=0.2)  # netted to a 0.4 MW charge
    return p


def _px(charge=30.0, discharge=150.0, other=80.0):
    s = pd.Series(other, index=HOURS)
    s.iloc[[2, 3, 10]] = charge
    s.iloc[[18, 19]] = discharge
    return s


def test_block_surplus_vwap_and_validation():
    b = BlockOrder("s", "sell", 50.0, {HOURS[0]: 1.0, HOURS[1]: 3.0})
    px = pd.Series([40.0, 80.0], index=HOURS[:2])
    assert b.surplus(px) == pytest.approx(1 * (40 - 50) + 3 * (80 - 50))
    assert b.vwap(px) == pytest.approx((40 + 240) / 4)
    buy = BlockOrder("b", "buy", 50.0, {HOURS[0]: 2.0})
    assert buy.surplus(px) == pytest.approx(2 * (50 - 40))
    with pytest.raises(ValueError):
        BlockOrder("x", "both", 0.0, {})
    with pytest.raises(ValueError):
        BlockOrder("x", "buy", 0.0, {HOURS[0]: -1.0})
    with pytest.raises(ValueError):
        BlockOrder("x", "buy", 0.0, {HOURS[0]: 1.0}, mar=0.5)


def test_sdac_min_price_switch_date():
    assert sdac_min_price("2026-05-28") == -500.0
    assert sdac_min_price("2026-05-29") == -600.0


def test_family_surplus_equals_plan_cash_minus_margin():
    fam = build_spread_family(_plan(), HOURS, COSTS, margin_mult=1.0)
    assert fam.parent.volume_mwh == pytest.approx(2.4) and fam.child.volume_mwh == pytest.approx(1.8)
    assert fam.margin_eur == pytest.approx(5.05 * 4.2)
    rng = np.random.default_rng(0)
    for _ in range(20):
        px = pd.Series(rng.normal(80, 60, 24), index=HOURS)
        cash = sum(v * px[t] for t, v in fam.child.volumes.items()) - sum(v * px[t] for t, v in fam.parent.volumes.items())
        fam_s = fam.parent.surplus(px) + fam.child.surplus(px)
        assert fam_s == pytest.approx(cash - fam.margin_eur)


def test_clearing_outcomes_follow_linked_block_rules():
    fam = build_spread_family(_plan(), HOURS, COSTS, margin_mult=1.0)
    good = clear_linked_pair(fam.parent, fam.child, _px(30.0, 150.0))
    assert good["outcome"] == "both"
    thin = clear_linked_pair(fam.parent, fam.child, _px(60.0, 70.0))  # cash 1.8*70 - 2.4*60 < margin
    assert thin["outcome"] == "none"
    # Deeply negative charge hours: the parent is in the money alone; the discharge VWAP is below the
    # 0 EUR/MWh floor, so the child (an out-of-the-money leaf) cannot be accepted.
    neg = clear_linked_pair(fam.parent, fam.child, _px(-200.0, -5.0))
    assert neg["outcome"] == "parent_only"
    sched = apply_outcome(fam, "parent_only")
    assert sched[HOURS[2]].charge_mw == 1.0 and sched[HOURS[18]].discharge_mw == 0.0
    assert apply_outcome(fam, "none")[HOURS[3]].charge_mw == 0.0
    assert apply_outcome(fam, "both")[HOURS[19]].discharge_mw == pytest.approx(0.9)


def test_one_sided_plan_returns_none_and_limits_are_clipped():
    only_charge = {t: Decision(charge_mw=1.0) if i < 2 else Decision() for i, t in enumerate(HOURS)}
    assert build_spread_family(only_charge, HOURS, COSTS) is None
    huge = build_spread_family(_plan(), HOURS, ExecutionCosts(fee_eur_per_mwh=0.0, slippage_eur_per_mwh=0.0,
                                                              degradation_eur_per_mwh=400.0))
    assert huge.limits_clipped and huge.parent.limit == -500.0
    with pytest.raises(ValueError):
        build_spread_family(_plan(), HOURS, COSTS, margin_mult=-1.0)

"""v0.18.0: EPEX Exclusive Links family of candidate cycles (paper only, no orders)."""
from __future__ import annotations

import pandas as pd
import pytest

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.strategy import Decision
from gridpilot_forecast.exclusive_links import (
    apply_exclusive_outcome,
    build_alternative,
    build_exclusive_links,
    candidate_price_paths,
    clear_exclusive_links,
)

HOURS = pd.date_range("2026-03-10", periods=24, freq="h", tz="Europe/Berlin")
COSTS = ExecutionCosts(fee_eur_per_mwh=0.05, slippage_eur_per_mwh=0.0, degradation_eur_per_mwh=5.0)


def _cycle(ch_hours, dis_hours, ch=1.0, dis=0.9):
    p = {t: Decision() for t in HOURS}
    for h in ch_hours:
        p[HOURS[h]] = Decision(charge_mw=ch)
    for h in dis_hours:
        p[HOURS[h]] = Decision(discharge_mw=dis)
    return p


def test_alternative_children_are_single_period_and_value_equals_cash_minus_margin():
    alt = build_alternative("lock", _cycle((2, 3), (18, 19)), HOURS, COSTS, margin_mult=1.0)
    assert all(len(c.volumes) == 1 for c in alt.children) and len(alt.children) == 2
    px = pd.Series(80.0, index=HOURS)
    px.iloc[[2, 3]] = 30.0
    px.iloc[[18, 19]] = 150.0
    fam = build_exclusive_links({"lock": _cycle((2, 3), (18, 19))}, HOURS, COSTS)
    res = clear_exclusive_links(fam, px)
    cash = 2 * 0.9 * 150.0 - 2 * 1.0 * 30.0
    margin = 5.05 * (2.0 + 1.8)
    assert res["chosen"] == "lock"
    assert res["accepted_surplus"] == pytest.approx(cash - margin)
    assert alt.margin_eur == pytest.approx(margin)


def test_exchange_picks_the_best_candidate_and_rejects_all_when_every_cycle_loses():
    plans = {"lock": _cycle((2, 3), (18, 19)), "late": _cycle((3, 4), (19, 20))}
    fam = build_exclusive_links(plans, HOURS, COSTS)
    px = pd.Series(80.0, index=HOURS)
    px.iloc[[3, 4]] = 20.0  # late charge cheaper
    px.iloc[[19, 20]] = 200.0  # late discharge dearer
    res = clear_exclusive_links(fam, px)
    assert res["chosen"] == "late"
    assert res["per_alt"]["late"]["value"] > res["per_alt"]["lock"]["value"]
    sched = apply_exclusive_outcome(fam, res)
    assert sched[HOURS[2]].charge_mw == 0.0 and sched[HOURS[18]].discharge_mw == 0.0  # lock hours idle
    assert sched[HOURS[4]].charge_mw == 1.0 and sched[HOURS[20]].discharge_mw == 0.9
    flat = pd.Series(80.0, index=HOURS)  # no spread: both cycles lose fee + wear
    res0 = clear_exclusive_links(fam, flat)
    assert res0["chosen"] is None
    assert all(d.charge_mw == 0 and d.discharge_mw == 0 for d in apply_exclusive_outcome(fam, res0).values())


def test_out_of_money_child_is_dropped_but_parent_kept():
    fam = build_exclusive_links({"lock": _cycle((2, 3), (18, 19))}, HOURS, COSTS)
    px = pd.Series(80.0, index=HOURS)
    px.iloc[[2, 3]] = -50.0  # paid to charge
    px.iloc[18] = 300.0
    px.iloc[19] = -5.0  # below the 0 sell floor: leaf child cannot be accepted
    res = clear_exclusive_links(fam, px)
    assert res["chosen"] == "lock" and res["n_dropped_children"] == 1
    sched = apply_exclusive_outcome(fam, res)
    assert sched[HOURS[19]].discharge_mw == 0.0 and sched[HOURS[18]].discharge_mw == 0.9


def test_duplicates_and_one_sided_candidates_are_not_submitted_and_limits_enforced():
    lock = _cycle((2, 3), (18, 19))
    plans = {"lock": lock, "early": dict(lock), "p10": _cycle((2, 3), ())}
    fam = build_exclusive_links(plans, HOURS, COSTS)
    assert [a.name for a in fam.alternatives] == ["lock"]
    assert fam.meta["duplicates"] == {"early": "lock"} and fam.meta["one_sided"] == ["p10"]
    assert build_exclusive_links({"p10": _cycle((2,), ())}, HOURS, COSTS) is None


def test_candidate_paths_shift_by_one_hour_and_reject_unknown():
    fan = pd.DataFrame({"p10": range(24), "p50": [float(i) for i in range(24)], "p90": range(24)}, index=HOURS)
    paths = candidate_price_paths(fan, ("lock", "early", "late"))
    assert paths["early"].iloc[5] == 6.0 and paths["early"].iloc[-1] == 23.0
    assert paths["late"].iloc[5] == 4.0 and paths["late"].iloc[0] == 0.0
    with pytest.raises(ValueError):
        candidate_price_paths(fan, ("lock", "sideways"))

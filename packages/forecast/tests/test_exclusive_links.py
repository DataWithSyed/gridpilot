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


# --- v0.22.0: expanded candidate generators -------------------------------------------------

from gridpilot_forecast.exclusive_links import (  # noqa: E402
    CANDIDATE_PRESETS, MAX_EXCLUSIVE_PER_FAMILY, resolve_candidates)


def test_resolve_presets_lock_first_unique_and_capped():
    assert resolve_candidates("all6") == ("lock", "early", "late", "p10", "p90", "one_cycle")
    ext = resolve_candidates("ext13")
    assert ext[0] == "lock" and len(ext) == len(set(ext)) == 13 <= MAX_EXCLUSIVE_PER_FAMILY
    assert resolve_candidates("p75,all6,p75") == ("lock", "p75", "early", "late", "p10", "p90", "one_cycle")
    assert resolve_candidates(("lock",)) == ("lock",)
    with pytest.raises(ValueError):
        resolve_candidates("all6,sideways")
    assert set(CANDIDATE_PRESETS["vol"]) >= {"vol_hi", "vol_lo"}


def test_new_paths_shift_interpolate_and_scale_spread():
    p50 = [float(i) for i in range(24)]
    fan = pd.DataFrame({"p10": [x - 10 for x in p50], "p50": p50, "p90": [x + 20 for x in p50]}, index=HOURS)
    paths = candidate_price_paths(fan, resolve_candidates("ext13"))
    assert paths["early2"].iloc[5] == 7.0 and paths["early2"].iloc[-1] == 23.0
    assert paths["late2"].iloc[5] == 3.0 and paths["late2"].iloc[0] == 0.0
    assert paths["p25"].iloc[4] == pytest.approx(-1.0) and paths["p75"].iloc[4] == pytest.approx(14.0)
    m = 11.5
    assert paths["vol_hi"].iloc[0] == pytest.approx(m - 1.5 * m)
    assert paths["vol_lo"].mean() == pytest.approx(m) and paths["vol_lo"].iloc[23] == pytest.approx(m + 0.75 * 11.5)
    assert paths["two_cycle"].equals(paths["lock"])


def test_expanded_family_dedups_identical_schedules_and_stays_within_cap():
    lock = _cycle((2, 3), (18, 19))
    plans = {n: dict(lock) for n in resolve_candidates("ext13")}
    plans["p75"] = _cycle((3, 4), (19, 20))
    fam = build_exclusive_links(plans, HOURS, COSTS)
    assert [a.name for a in fam.alternatives] == ["lock", "p75"]
    assert len(fam.meta["duplicates"]) == 11 and len(fam.alternatives) <= MAX_EXCLUSIVE_PER_FAMILY
    many = {f"c{i}": _cycle((i % 12,), (12 + i % 12,), ch=1.0 + i / 100) for i in range(25)}
    with pytest.raises(ValueError):
        build_exclusive_links(many, HOURS, COSTS)

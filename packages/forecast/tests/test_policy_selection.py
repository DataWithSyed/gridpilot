import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in ("packages/forecast/src", "packages/core/src", "packages/backtest/src"):
    sys.path.insert(0, str(ROOT / p))

from gridpilot_forecast.policy_selection import (  # noqa: E402
    Candidate,
    bisect_addend,
    regret,
    select_policy,
    walk_forward_splits,
)


def test_select_policy_respects_warranty_and_falls_back():
    scores = {
        "a": [{"npv_eur": 100.0, "efc_y1": 400.0}],   # best NPV but breaks the warranty
        "b": [{"npv_eur": 90.0, "efc_y1": 360.0}],
        "c": [{"npv_eur": 80.0, "efc_y1": 300.0}],
    }
    assert select_policy(scores, annual_efc=365.0) == "b"
    # feasible in one calibration window but not the other -> infeasible
    two = {"a": [{"npv_eur": 100.0, "efc_y1": 360.0}, {"npv_eur": 100.0, "efc_y1": 370.0}],
           "b": [{"npv_eur": 50.0, "efc_y1": 300.0}, {"npv_eur": 50.0, "efc_y1": 300.0}]}
    assert select_policy(two) == "b"
    # nothing feasible -> lowest mean EFC
    none = {"a": [{"npv_eur": 1.0, "efc_y1": 500.0}], "b": [{"npv_eur": 0.0, "efc_y1": 420.0}]}
    assert select_policy(none) == "b"
    with pytest.raises(ValueError):
        select_policy({})


def test_bisect_addend_hits_target_on_monotone_curve():
    efc = lambda w: 600.0 - 25.0 * w  # noqa: E731  (365 EFC at w = 9.4)
    w = bisect_addend(efc, 365.0, lo=0.0, hi=30.0, iters=20)
    assert efc(w) <= 365.0
    assert w == pytest.approx(9.4, abs=1e-3)
    assert bisect_addend(lambda x: 1000.0, 365.0, hi=30.0) == 30.0  # cannot reach: returns hi


def test_walk_forward_splits_and_candidate_budget():
    assert walk_forward_splits(["W1", "W2", "W3"]) == [(["W1"], "W2"), (["W2"], "W3")]
    assert walk_forward_splits(["W1", "W2", "W3"], expanding=True) == [(["W1"], "W2"), (["W1", "W2"], "W3")]
    assert Candidate("x", 10.0).budget() is None
    b = Candidate("s", 1.63, "shadow", 5.0).budget()
    assert b.mode == "shadow" and b.lambda_max == 5.0 and b.bank_ref_efc == 30.0
    assert Candidate("f", 1.63, "flat").budget().allowance_efc() == pytest.approx(1.0)


def test_regret_uses_feasible_best():
    t = {"a": {"npv_eur": 120.0, "efc_y1": 400.0}, "b": {"npv_eur": 100.0, "efc_y1": 360.0},
         "c": {"npv_eur": 90.0, "efc_y1": 300.0}}
    r = regret(t, "c")
    assert r["best_in_hindsight"] == "b" and r["regret_eur"] == pytest.approx(10.0)
    assert regret(t, "c", feasible_only=False)["regret_eur"] == pytest.approx(30.0)
    # a chosen policy that breaks the warranty on the test window gets no (negative) regret
    bad = regret(t, "a")
    assert bad["chosen_feasible"] is False and bad["regret_eur"] is None and bad["best_in_hindsight"] == "b"

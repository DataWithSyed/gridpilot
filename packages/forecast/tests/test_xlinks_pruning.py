"""v0.23.0: causal Exclusive Links candidate pruning (paper only)."""
from __future__ import annotations

import pytest

from gridpilot_forecast.xlinks_pruning import CausalCandidatePruner, values_with_duplicates

POOL = ("lock", "a", "b", "c", "d")


def test_warmup_uses_pool_order_then_trailing_mean():
    p = CausalCandidatePruner(POOL, top_m=3, window_days=5, min_days=2)
    assert p.select("d1") == ("lock", "a", "b")
    p.record("d1", {"lock": 1, "a": 0, "b": 0, "c": 5, "d": 4})
    assert p.select("d2") == ("lock", "a", "b")  # still warm-up (1 < 2 days)
    p.record("d2", {"lock": 1, "a": 0, "b": 0, "c": 5, "d": 4})
    assert p.select("d3") == ("lock", "c", "d")
    assert [e["mode"] for e in p.log] == ["warmup_priority_order", "warmup_priority_order", "causal_trailing_mean"]


def test_lock_always_kept_even_if_worst_and_ties_keep_pool_order():
    p = CausalCandidatePruner(POOL, top_m=2, window_days=3, min_days=0)
    p.record("d1", {"lock": -10, "a": 1, "b": 1, "c": 1, "d": 1})
    assert p.select() == ("lock", "a")


def test_window_forgets_old_days_and_duplicate_record_ignored():
    p = CausalCandidatePruner(POOL, top_m=2, window_days=2, min_days=0)
    p.record("d1", {"a": 100})
    p.record("d1", {"b": 999})  # same day twice: ignored
    assert p.scores()["b"] == 0
    p.record("d2", {"b": 10})
    p.record("d3", {"b": 10})  # d1 drops out of the 2-day window
    assert p.scores()["a"] == 0 and p.select() == ("lock", "b")


def test_full_pool_when_top_m_covers_it():
    p = CausalCandidatePruner(POOL, top_m=9)
    assert p.select() == POOL


def test_values_with_duplicates_modes():
    vals = {"lock": 5.0, "a": 2.0}
    dup = {"b": "lock"}
    assert values_with_duplicates(vals, dup, POOL) == {"lock": 5.0, "a": 2.0, "b": 5.0, "c": 0.0, "d": 0.0}
    assert values_with_duplicates(vals, dup, POOL, dup_value="zero")["b"] == 0.0
    with pytest.raises(ValueError):
        values_with_duplicates(vals, dup, POOL, dup_value="x")


def test_invalid_construction():
    with pytest.raises(ValueError):
        CausalCandidatePruner(("a", "b"), top_m=2)
    with pytest.raises(ValueError):
        CausalCandidatePruner(POOL, top_m=0)

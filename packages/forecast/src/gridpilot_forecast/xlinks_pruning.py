"""Causal candidate pruning for Exclusive Links families (v0.23.0). Paper trading only.

v0.22.0 showed a larger candidate family (ext13) earns more than the hand-picked six (all6). When the
number of exclusive blocks a desk is willing to submit is capped (operational limit, review effort,
or a lower venue cap), which candidates should fill the slots? This module keeps the lock and fills
the remaining ``top_m - 1`` slots with the candidates whose *counterfactual* clearing value at the
realised DA prices was highest over a trailing window of past delivery days.

Causality: the value of every pool candidate for delivery day D is computed only after D's DA results
are public (the shadow clearing of the full pool); it is used for selections made at later gate
closures. Days whose values are unknown (warm-up) fall back to the pool order (priority order).
"""
from __future__ import annotations

from collections import deque

__all__ = ["CausalCandidatePruner", "DUP_VALUE_MODES", "values_with_duplicates"]


DUP_VALUE_MODES = ("inherit", "zero")


def values_with_duplicates(per_alt_values: dict, duplicates: dict, pool, dup_value: str = "inherit") -> dict:
    """Counterfactual value per pool name; one-sided / unbuildable candidates score 0.

    dup_value="inherit" (pre-declared v0.23.0 rule): a duplicate scores the value of the schedule it
    copied. dup_value="zero" (post-hoc fix): a duplicate scores 0, because a schedule identical to an
    earlier candidate adds nothing to the family and would waste a slot.
    """
    if dup_value not in DUP_VALUE_MODES:
        raise ValueError(f"dup_value must be one of {DUP_VALUE_MODES}")
    out = {}
    for name in pool:
        if name in duplicates:
            out[name] = float(per_alt_values.get(duplicates[name], 0.0)) if dup_value == "inherit" else 0.0
        else:
            out[name] = float(per_alt_values.get(name, 0.0))
    return out


class CausalCandidatePruner:
    """Trailing-mean scorer; ``select`` returns lock + best (top_m - 1) by past mean value."""

    def __init__(self, pool, top_m: int, window_days: int = 28, min_days: int = 7):
        pool = tuple(pool)
        if "lock" not in pool:
            raise ValueError("pool must include 'lock'")
        if top_m < 1:
            raise ValueError("top_m must be >= 1")
        if window_days < 1 or min_days < 0:
            raise ValueError("window_days >= 1 and min_days >= 0 required")
        self.pool = pool
        self.top_m = int(top_m)
        self.window_days = int(window_days)
        self.min_days = int(min_days)
        self.history: deque = deque(maxlen=self.window_days)
        self.recorded_days: list[str] = []
        self.log: list[dict] = []

    def record(self, delivery_day: str, values: dict) -> None:
        """Store one delivery day's counterfactual values (call after its DA results are public)."""
        if delivery_day in self.recorded_days:
            return
        self.recorded_days.append(delivery_day)
        self.history.append({n: float(values.get(n, 0.0)) for n in self.pool})

    def scores(self) -> dict:
        if not self.history:
            return {n: 0.0 for n in self.pool}
        h = list(self.history)
        return {n: sum(d[n] for d in h) / len(h) for n in self.pool}

    def select(self, delivery_day: str | None = None) -> tuple:
        if self.top_m >= len(self.pool):
            sel = self.pool
            mode = "full_pool"
        elif len(self.history) < self.min_days:
            sel = self.pool[: self.top_m]
            mode = "warmup_priority_order"
        else:
            sc = self.scores()
            rest = [n for n in self.pool if n != "lock"]
            # stable sort: ties keep pool (priority) order
            ranked = sorted(rest, key=lambda n: -sc[n])
            keep = set(ranked[: self.top_m - 1])
            sel = ("lock",) + tuple(n for n in self.pool if n in keep)
            mode = "causal_trailing_mean"
        self.log.append({"delivery_day": delivery_day, "mode": mode, "selected": list(sel),
                         "n_history": len(self.history)})
        return tuple(sel)

"""Walk-forward (out-of-sample) selection of a warranty-budget dispatch policy (paper only).

v0.8.0 picked the shadow-price ceiling ``lambda_max`` and the "hindsight" constant wear addend on
the same year that was then reported. This module makes the choice causal: a policy is chosen
on one or more CALIBRATION windows and only then evaluated on a later TEST window.

Selection rule (deliberately simple, stated up front): among candidates whose calibration
year-1 throughput respects the warranty (EFC <= ``annual_efc + tol``) in every calibration window,
pick the highest mean 15-y NPV; if none is feasible, pick the lowest mean EFC. A constant
wear addend "tuned to land on the warranty" is itself a candidate, but its value is the one
bisected on the calibration window(s), never on the test window.

Nothing here touches an exchange; it only ranks paper-trading results.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

import numpy as np

from .degradation import EfcBudget


@dataclass(frozen=True)
class Candidate:
    """A dispatch policy: LP wear addend plus an optional causal EFC budget."""

    name: str
    wear: float
    mode: str | None = None          # None (no cap) | "flat" | "bank" | "shadow"
    lambda_max: float = 0.0
    bank_ref_efc: float = 30.0

    def budget(self, annual_efc: float = 365.0, daily_max_efc: float = 2.0) -> EfcBudget | None:
        if self.mode is None:
            return None
        kw = {"lambda_max": self.lambda_max, "bank_ref_efc": self.bank_ref_efc} if self.mode == "shadow" else {}
        return EfcBudget(annual_efc=annual_efc, mode=self.mode, daily_max_efc=daily_max_efc, **kw)


def select_policy(scores: dict[str, list[dict]], annual_efc: float = 365.0, tol: float = 0.5) -> str:
    """Pick a candidate from calibration scores.

    ``scores[name]`` is a list (one per calibration window) of dicts with ``npv_eur`` and
    ``efc_y1``. Feasible = ``efc_y1 <= annual_efc + tol`` in every window. Ties break by name
    order so the choice is deterministic.
    """
    if not scores:
        raise ValueError("no candidates")
    feas = {n: s for n, s in scores.items() if all(w["efc_y1"] <= annual_efc + tol for w in s)}
    if feas:
        return max(sorted(feas), key=lambda n: float(np.mean([w["npv_eur"] for w in feas[n]])))
    return min(sorted(scores), key=lambda n: float(np.mean([w["efc_y1"] for w in scores[n]])))


def bisect_addend(efc_at: Callable[[float], float], target_efc: float, lo: float = 0.0, hi: float = 30.0,
                  iters: int = 9) -> float:
    """Smallest constant wear addend (to bisection precision) whose year EFC is <= ``target_efc``.

    ``efc_at(w)`` must be non-increasing in ``w`` (a higher wear cost never adds cycles)."""
    if efc_at(hi) > target_efc:
        return float(hi)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        if efc_at(mid) > target_efc:
            lo = mid
        else:
            hi = mid
    return float(hi)


def walk_forward_splits(windows: Iterable[str], expanding: bool = False) -> list[tuple[list[str], str]]:
    """(calibration windows, test window) pairs. Rolling uses only the previous window;
    expanding uses every earlier window."""
    w = list(windows)
    out = []
    for i in range(1, len(w)):
        out.append((w[:i] if expanding else [w[i - 1]], w[i]))
    return out


def regret(test_scores: dict[str, dict], chosen: str, feasible_only: bool = True, annual_efc: float = 365.0,
           tol: float = 0.5) -> dict:
    """NPV gap between the chosen policy and the best policy in hindsight on the test window.

    With ``feasible_only`` the benchmark is the best policy that meets the warranty on the test
    window. If the chosen policy itself breaks the warranty there, its NPV is not comparable (it
    bought extra cash with cycles it was not allowed to use), so ``regret_eur`` is ``None``."""
    feasible = {n: s["efc_y1"] <= annual_efc + tol for n, s in test_scores.items()}
    pool = {n: s for n, s in test_scores.items() if (not feasible_only) or feasible[n]}
    if not pool:
        pool = test_scores
    best = max(sorted(pool), key=lambda n: pool[n]["npv_eur"])
    gap = pool[best]["npv_eur"] - test_scores[chosen]["npv_eur"]
    return {"best_in_hindsight": best, "best_npv_eur": pool[best]["npv_eur"],
            "chosen_npv_eur": test_scores[chosen]["npv_eur"], "chosen_feasible": feasible[chosen],
            "regret_eur": None if (feasible_only and not feasible[chosen]) else gap}

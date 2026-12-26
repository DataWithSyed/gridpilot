"""Multi-year stability helpers for paper-trading benchmark comparisons (v0.26.0).

Pure pandas / numpy utilities used by packages/simulator/scripts/run_xlinks_multiyear_sim.py:

* check_windows_disjoint - ordered, non-overlapping evaluation windows.
* stratified_block_bootstrap_ci - moving-block bootstrap of a mean daily difference,
  resampling blocks inside each window so no block straddles a window boundary.
* daily_price_spread / tercile_labels - ex-post volatility regimes of delivery days
  (descriptive breakdown only; never used to place an order).
* regime_breakdown - mean daily difference per regime with a stratified block bootstrap CI.
* walk_forward_selection - pick the arm with the best mean daily net on earlier windows,
  score it on the next window, and report regret against the best arm of that window.

Paper trading only: no orders, no exchange connectivity.
"""
from __future__ import annotations

from typing import Mapping, Sequence

import numpy as np
import pandas as pd

REGIMES = ("vol_lo", "vol_mid", "vol_hi")


def check_windows_disjoint(windows: Mapping[str, tuple[str, str]]) -> list[str]:
    """Return window names in chronological order; raise if any two windows overlap."""
    items = sorted(windows.items(), key=lambda kv: pd.Timestamp(kv[1][0]))
    prev_end = None
    for name, (s, e) in items:
        s_ts, e_ts = pd.Timestamp(s), pd.Timestamp(e)
        if e_ts < s_ts:
            raise ValueError(f"window {name}: end before start")
        if prev_end is not None and s_ts <= prev_end:
            raise ValueError(f"window {name} overlaps the previous window")
        prev_end = e_ts
    return [n for n, _ in items]


def stratified_block_bootstrap_ci(diffs_by_window: Mapping[str, pd.Series], *, block: int = 7,
                                  n_boot: int = 1000, alpha: float = 0.05, seed: int = 0,
                                  mask_by_window: Mapping[str, pd.Series] | None = None) -> dict:
    """Mean of pooled daily differences with a percentile CI from a within-window block bootstrap.

    Each draw resamples moving blocks inside every window separately and pools the resampled
    days (optionally only days where mask_by_window is true, e.g. one volatility regime).
    """
    rng = np.random.default_rng(seed)
    parts, masks = [], []
    for w, d in diffs_by_window.items():
        x = np.asarray(d, float)
        m = np.ones(len(x), bool) if mask_by_window is None else np.asarray(mask_by_window[w], bool)
        if len(m) != len(x):
            raise ValueError(f"mask for {w} has length {len(m)}, expected {len(x)}")
        parts.append(x)
        masks.append(m)
    obs_vals = np.concatenate([x[m] for x, m in zip(parts, masks)]) if parts else np.array([])
    if len(obs_vals) == 0:
        return {"mean_diff": float("nan"), "ci_low": float("nan"), "ci_high": float("nan"), "n_days": 0}
    boots = np.empty(n_boot)
    for i in range(n_boot):
        vals = []
        for x, m in zip(parts, masks):
            if len(x) == 0:
                continue
            b = max(1, min(int(block), len(x)))
            n_blocks = int(np.ceil(len(x) / b))
            starts = rng.integers(0, len(x) - b + 1, size=n_blocks)
            idx = (starts[:, None] + np.arange(b)[None, :]).ravel()[: len(x)]
            vals.append(x[idx][m[idx]])
        cat = np.concatenate(vals) if vals else np.array([])
        boots[i] = cat.mean() if len(cat) else np.nan
    boots = boots[np.isfinite(boots)]
    lo, hi = np.percentile(boots, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return {"mean_diff": float(obs_vals.mean()), "ci_low": float(lo), "ci_high": float(hi),
            "n_days": int(len(obs_vals)), "block": int(block), "n_boot": int(n_boot)}


def daily_price_spread(prices: pd.Series) -> pd.Series:
    """Realised daily max - min of hourly day-ahead prices per Berlin delivery day (EUR/MWh)."""
    p = prices.dropna().astype(float)
    idx = pd.DatetimeIndex(p.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    day = idx.tz_convert("Europe/Berlin").date
    g = p.groupby(day)
    out = g.max() - g.min()
    out.index = pd.to_datetime(out.index)
    return out


def tercile_labels(spread: pd.Series) -> pd.Series:
    """Label days vol_lo / vol_mid / vol_hi by terciles of spread (within the given sample)."""
    s = spread.astype(float)
    q1, q2 = s.quantile([1 / 3, 2 / 3]).to_numpy()
    lab = np.where(s <= q1, REGIMES[0], np.where(s <= q2, REGIMES[1], REGIMES[2]))
    return pd.Series(lab, index=s.index, name="regime")


def regime_breakdown(diffs_by_window: Mapping[str, pd.Series], labels_by_window: Mapping[str, pd.Series],
                     *, block: int = 7, n_boot: int = 1000, seed: int = 0) -> dict:
    """Per-regime mean daily difference (pooled over windows) with stratified block bootstrap CIs."""
    out = {}
    for reg in REGIMES:
        masks = {}
        better = worse = 0
        for w, d in diffs_by_window.items():
            lab = labels_by_window[w].reindex(pd.DatetimeIndex(d.index))
            m = (lab == reg).to_numpy()
            masks[w] = m
            better += int((d.to_numpy()[m] > 1e-6).sum())
            worse += int((d.to_numpy()[m] < -1e-6).sum())
        ci = stratified_block_bootstrap_ci(diffs_by_window, block=block, n_boot=n_boot, seed=seed,
                                          mask_by_window=masks)
        ci.update({"days_better": better, "days_worse": worse})
        out[reg] = ci
    return out


def walk_forward_selection(daily_by_window: Mapping[str, Mapping[str, pd.Series]], order: Sequence[str],
                           arms: Sequence[str], *, baseline: str) -> list[dict]:
    """Walk-forward arm choice: for each window after the first, pick the arm with the highest mean
    daily net over all earlier windows (ties keep the earlier arm in arms), then score the pick on
    the next window against baseline and against the best arm of that window (regret)."""
    rows = []
    for i in range(1, len(order)):
        train = list(order[:i])
        test = order[i]
        scores = {a: float(np.mean([daily_by_window[w][a].mean() for w in train])) for a in arms}
        pick = max(arms, key=lambda a: (scores[a], -arms.index(a)))
        test_means = {a: float(daily_by_window[test][a].mean()) for a in arms}
        best = max(arms, key=lambda a: (test_means[a], -arms.index(a)))
        rows.append({"train_windows": train, "test_window": test, "train_scores_eur_per_day": scores,
                     "selected": pick, "test_mean_selected": test_means[pick],
                     "test_mean_baseline": test_means[baseline],
                     "selected_minus_baseline_eur_per_day": test_means[pick] - test_means[baseline],
                     "best_in_test": best, "regret_eur_per_day": test_means[best] - test_means[pick]})
    return rows

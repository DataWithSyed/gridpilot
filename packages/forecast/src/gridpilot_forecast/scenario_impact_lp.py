"""Joint price-and-impact scenario LP for a firm daily paper schedule (v0.28.0).

Each scenario pairs a price path with an impact coefficient. The battery commits to one firm
schedule before the auction and returns to its starting energy at the end of the day, so every
scenario (and the realised day) is physically feasible.

    maximise (1 - risk_weight) * E[V] + risk_weight * lower_tail_CVaR(V)
    V_s = sum_t [discharge_t * (p_st - cost) - charge_t * (p_st + cost)] - sum_t k_s * q_t^2

Paper trading only; no orders and no exchange connectivity.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, csr_matrix

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.battery import BatteryConfig


@dataclass
class ScenarioSchedule:
    charge: np.ndarray
    discharge: np.ndarray
    objective: float
    scenario_values: np.ndarray

def daily_impact_slopes(frame: pd.DataFrame, tz: str = "Europe/Berlin") -> pd.Series:
    """PROXY daily slope (EUR/MWh per MW): within-day OLS of DA price on TSO residual-load forecast.

    Negative estimates are clipped to zero. Days with fewer than 12 complete hours or no variation
    are omitted.
    """
    rl = frame["load_fc"] - frame["solar_fc"] - frame["wind_onshore_fc"] - frame["wind_offshore_fc"]
    d = pd.DataFrame({"p": frame["price"].astype(float), "x": rl.astype(float)}).dropna()
    out = {}
    for day, g in d.groupby(d.index.tz_convert(tz).strftime("%Y-%m-%d")):
        if len(g) < 12:
            continue
        x = g["x"].to_numpy() - g["x"].mean()
        p = g["p"].to_numpy() - g["p"].mean()
        sxx = float(x @ x)
        if sxx > 0:
            out[day] = max(0.0, float(x @ p) / sxx)
    return pd.Series(out, dtype=float, name="daily_slope_eur_mwh_per_mw").sort_index()


def joint_scenarios(
    day: str,
    forecasts: dict[str, pd.Series],
    prices: pd.Series,
    daily_slopes: pd.Series,
    *,
    lookback_days: int = 60,
    n_scenarios: int = 20,
    min_days: int = 10,
    tz: str = "Europe/Berlin",
) -> tuple[np.ndarray, np.ndarray, list[str]] | None:
    """Price scenarios centred on today's forecast, paired with the same past day's impact slope.

    Only delivery dates strictly before day and within lookback_days calendar days are used.
    Day-ahead prices of every such date are public at the 12:00 D-1 gate. Residual-load forecasts are
    the cached TSO series (latest revision; see repository limitations).
    """
    if lookback_days < 1 or n_scenarios < 1 or min_days < 1:
        raise ValueError("lookback_days, n_scenarios and min_days must be positive")
    today = forecasts[day]
    target = pd.Timestamp(day)
    first = (target - pd.Timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    hours = today.index.tz_convert(tz).hour
    usable = []
    for h in sorted(forecasts):
        if not (first <= h < day) or h not in daily_slopes.index:
            continue
        f = forecasts[h]
        if f.empty:
            continue
        r = prices.reindex(f.index)
        if r.isna().any() or f.isna().any() or not np.isfinite(daily_slopes.loc[h]):
            continue
        usable.append(h)
    if len(usable) < min_days:
        return None
    if len(usable) > n_scenarios:
        pick = np.linspace(0, len(usable) - 1, n_scenarios).round().astype(int)
        usable = [usable[i] for i in pick]
    paths = []
    for h in usable:
        f = forecasts[h]
        err = prices.reindex(f.index).to_numpy(float) - f.to_numpy(float)
        by_hour: dict[int, float] = {}
        for hr, e in zip(f.index.tz_convert(tz).hour, err):
            by_hour.setdefault(int(hr), float(e))
        fallback = float(err.mean())
        paths.append(today.to_numpy(float) + np.array([by_hour.get(int(hr), fallback) for hr in hours]))
    return np.vstack(paths), daily_slopes.loc[usable].to_numpy(float), usable


def scenario_cash(charge, discharge, prices, impact, costs: ExecutionCosts) -> np.ndarray:
    """Exact settlement value (EUR) of an hourly schedule in every scenario."""
    p = np.atleast_2d(np.asarray(prices, float))
    c = np.asarray(charge, float)
    d = np.asarray(discharge, float)
    k = np.broadcast_to(np.asarray(impact, float), (p.shape[0],))
    add = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    return p @ (d - c) - add * float((d + c).sum()) - k * float(((c - d) ** 2).sum())


def lower_tail(values, alpha: float = 0.10, weights=None) -> float:
    """Mean of the worst alpha probability mass (fractional mass allowed)."""
    v = np.asarray(values, float)
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be in (0, 1]")
    w = np.full(len(v), 1 / len(v)) if weights is None else np.asarray(weights, float)
    remaining = alpha
    total = 0.0
    for i in np.argsort(v, kind="stable"):
        take = min(remaining, float(w[i]))
        total += take * v[i]
        remaining -= take
        if remaining <= 1e-12:
            break
    return float(total / alpha)


def solve_scenario_impact(
    prices,
    impact,
    battery: BatteryConfig,
    costs: ExecutionCosts,
    *,
    risk_weight: float = 0.5,
    alpha: float = 0.10,
    weights=None,
    segments: int = 4,
) -> ScenarioSchedule:
    """Solve the hourly joint scenario LP. The day starts and ends at battery.initial_soc."""
    p = np.atleast_2d(np.asarray(prices, dtype=float))
    if p.ndim != 2 or p.shape[0] == 0 or p.shape[1] == 0 or not np.isfinite(p).all():
        raise ValueError("prices must be a non-empty finite (scenarios, hours) array")
    s_n, t_n = p.shape
    k = np.broadcast_to(np.asarray(impact, dtype=float), (s_n,)).astype(float)
    if not np.isfinite(k).all() or (k < 0).any():
        raise ValueError("impact must be finite and non-negative")
    if not 0 <= risk_weight <= 1:
        raise ValueError("risk_weight must be in [0, 1]")
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be in (0, 1]")
    if int(segments) != segments or segments < 1:
        raise ValueError("segments must be a positive integer")
    w = np.full(s_n, 1.0 / s_n) if weights is None else np.asarray(weights, dtype=float)
    if w.shape != (s_n,) or not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise ValueError("weights must be non-negative with positive sum")
    w = w / w.sum()

    use_impact = bool((k > 0).any())
    g = int(segments) if use_impact else 1
    width = battery.power_mw / g
    nx = 2 * t_n * g
    risk = risk_weight > 0
    eta = nx
    u0 = nx + 1
    nv = nx + (1 + s_n if risk else 0)

    direction = np.repeat(np.arange(2), t_n * g)
    hour = np.tile(np.repeat(np.arange(t_n), g), 2)
    seg = np.tile(np.arange(g), 2 * t_n)
    cols = np.arange(nx)
    agg = coo_matrix((np.ones(nx), (direction * t_n + hour, cols)), shape=(2 * t_n, nx)).tocsr()

    add = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    marginal_sq = (2 * seg + 1) * width if use_impact else np.zeros(nx)
    signed_d = np.where(direction == 0, -1.0, 1.0)
    value = signed_d[None, :] * p[:, hour] - add - k[:, None] * marginal_sq[None, :]
    objective = np.zeros(nv)
    objective[:nx] = -(1.0 - risk_weight) * (w @ value)

    rows, cs, vals, rhs = [], [], [], []
    r = 0

    def add_row(indices, coefficients, bound):
        nonlocal r
        indices = np.asarray(indices, int)
        rows.extend([r] * len(indices))
        cs.extend(indices.tolist())
        vals.extend(np.asarray(coefficients, float).tolist())
        rhs.append(float(bound))
        r += 1

    delta = np.where(direction == 0, battery.eta_charge, -1.0 / battery.eta_discharge)
    e0 = battery.initial_soc * battery.energy_mwh
    for t in range(t_n - 1):
        m = hour <= t
        add_row(cols[m], delta[m], battery.soc_max * battery.energy_mwh - e0)
        add_row(cols[m], -delta[m], e0 - battery.soc_min * battery.energy_mwh)
    if risk:
        objective[eta] = -risk_weight
        objective[u0:] = risk_weight * w / alpha
        for s in range(s_n):
            add_row(np.concatenate([cols, [eta, u0 + s]]),
                    np.concatenate([-value[s], [1.0, -1.0]]), 0.0)

    a_ub = coo_matrix((vals, (rows, cs)), shape=(r, nv)).tocsr()
    a_eq = csr_matrix((delta, (np.zeros(nx, int), cols)), shape=(1, nv))
    bounds = [(0.0, width)] * nx
    if risk:
        bounds += [(None, None)] + [(0.0, None)] * s_n
    res = linprog(objective, A_ub=a_ub, b_ub=np.asarray(rhs), A_eq=a_eq, b_eq=[0.0],
                  bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(f"scenario impact LP failed: {res.message}")
    q = agg @ res.x[:nx]
    c = np.clip(q[:t_n], 0.0, None)
    d = np.clip(q[t_n:], 0.0, None)
    return ScenarioSchedule(c, d, float(-res.fun), scenario_cash(c, d, p, k, costs))


ABLATION_ARMS = ("p50_fixed", "bias_level", "bias_hourly", "slope_recent", "neutral")


def ablation_inputs(arm: str, p50, paths, past_slopes, fixed_slope: float) -> tuple[np.ndarray, float]:
    """Planning price path and impact slope (EUR/MWh per MW) for the risk-neutral ablation arms (v0.29.0).

    The v0.28.0 risk-neutral scenario LP changes two things at once: its price path is today's P50 plus the
    mean past forecast error by clock hour (a causal bias correction), and its impact slope is the mean of
    the scenario days' daily PROXY slopes instead of the fixed pre-window slope. The arms separate them:

    * p50_fixed: P50 and the fixed slope (v0.28.0 baseline)
    * bias_level: P50 + one scalar, the mean past error over all hours; fixed slope
    * bias_hourly: mean of the scenario paths (P50 + hourly mean error); fixed slope
    * slope_recent: P50 and the mean recent slope
    * neutral: both changes (identical to the v0.28.0 risk-neutral arm)
    """
    f = np.asarray(p50, dtype=float)
    s = np.atleast_2d(np.asarray(paths, dtype=float))
    k = np.asarray(past_slopes, dtype=float)
    if s.shape[1] != f.shape[0]:
        raise ValueError("paths must have one column per forecast hour")
    if arm == "p50_fixed":
        return f.copy(), float(fixed_slope)
    if arm == "bias_level":
        return f + float((s - f[None, :]).mean()), float(fixed_slope)
    if arm == "bias_hourly":
        return s.mean(axis=0), float(fixed_slope)
    if arm == "slope_recent":
        return f.copy(), float(k.mean())
    if arm == "neutral":
        return s.mean(axis=0), float(k.mean())
    raise ValueError(f"unknown ablation arm {arm!r}")


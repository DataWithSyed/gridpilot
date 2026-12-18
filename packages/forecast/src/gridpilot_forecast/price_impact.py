"""Own-volume price impact for the paper simulator (v0.19.0).

Paper trading only. Nothing here sends an order.

Every published GridPilot result so far assumes a **price taker**: a 1 MW / 2 MWh unit does not move
the DE-LU day-ahead price. v0.18.0 Exclusive Links was the best paper result (+10.36 EUR/day vs the
lock). Part of that gain comes from letting the exchange choose the cycle at the realised prices,
and those prices ignore the family's own volume. This module provides a transparent,
**data-derived proxy** for the supply/demand-curve slope so the result can be stress-tested for
fleet sizes where the price-taker assumption fails.

Slope proxy (a PROXY, not an observed bid-curve slope): ``within_day_slope`` is the OLS slope of the
hourly DA price on the TSO day-ahead residual-load forecast (load - wind - solar, published before
the auction) after removing each day's mean. It measures how much the price moves *within a day*
per GW of residual load, which is the margin a storage portfolio shifts. The forecast is used as
the regressor because it is set before the auction (no reverse causality from price to RL).
Caveats: the slope is reduced-form (includes neighbour flows through market coupling and any
demand response); forecast errors attenuate it towards zero; one linear slope ignores the steep
tails of the curve. The stress test therefore sweeps x0.5 / x1 / x2 around the estimate.

Impact model: a fleet of N MW of identical units bidding as one portfolio moves the price by
slope x N x q, where q is the per-unit net position (MW, + = buy). Per simulated 1 MW unit that is
k = slope [EUR/MWh per MW] x N [MW]. The cash of a schedule then falls by exactly k x sum(q^2)
compared with the price-taker cash (``impact_cost``).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def residual_load_forecast(frame: pd.DataFrame) -> pd.Series:
    """TSO day-ahead residual-load forecast (MW) = load_fc - solar_fc - wind_onshore_fc - wind_offshore_fc."""
    return (frame["load_fc"] - frame["solar_fc"] - frame["wind_onshore_fc"] - frame["wind_offshore_fc"]).rename("rl_fc")


def within_day_slope(price: pd.Series, regressor: pd.Series, tz: str = "Europe/Berlin") -> dict:
    """OLS slope of price on regressor after demeaning both within each local calendar day.

    Returns slope (EUR/MWh per MW of the regressor), its value per GW, the number of hours and days,
    and R^2 of the within-day fit. Hours with a missing value are dropped; days with < 12 hours left
    are dropped so a day mean is meaningful.
    """
    d = pd.concat({"p": price.astype(float), "x": regressor.astype(float)}, axis=1).dropna()
    if d.empty:
        raise ValueError("no overlapping hours")
    idx = d.index.tz_convert(tz) if d.index.tz is not None else d.index
    day = pd.Index(idx.date)
    n_day = d.groupby(day)["p"].transform("size")
    d = d[n_day.to_numpy() >= 12]
    day = day[n_day.to_numpy() >= 12]
    pm = d["p"] - d.groupby(day)["p"].transform("mean").to_numpy()
    xm = d["x"] - d.groupby(day)["x"].transform("mean").to_numpy()
    sxx = float((xm * xm).sum())
    if sxx <= 0:
        raise ValueError("regressor has no within-day variation")
    b = float((xm * pm).sum()) / sxx
    resid = pm - b * xm
    r2 = 1.0 - float((resid ** 2).sum()) / float((pm ** 2).sum()) if float((pm ** 2).sum()) > 0 else float("nan")
    return {"slope_eur_mwh_per_mw": b, "slope_eur_mwh_per_gw": b * 1000.0, "hours": int(len(d)),
            "days": int(pd.Index(day).nunique()), "within_r2": r2}


def per_unit_impact(slope_eur_mwh_per_mw: float, fleet_mw: float) -> float:
    """k (EUR/MWh per MW of one simulated unit's position) for a fleet of ``fleet_mw`` identical units."""
    if slope_eur_mwh_per_mw < 0 or fleet_mw < 0:
        raise ValueError("slope and fleet size must be >= 0")
    return float(slope_eur_mwh_per_mw) * float(fleet_mw)


def impact_cost(grid_in_mwh, grid_out_mwh, k: float, dt_h: float = 1.0) -> float:
    """Cash lost to own impact: sum_t k q_t^2 dt with q = (in - out) / dt (EUR).

    Price-taker cash is sum p (out - in); impacted cash is sum (p + k q)(out - in) = taker cash - k sum q^2 dt.
    """
    q = (np.asarray(grid_in_mwh, float) - np.asarray(grid_out_mwh, float)) / dt_h
    return float(k * np.sum(q * q) * dt_h)


# ---------------------------------------------------------------------------------------------
# v0.21.0: slope by residual-load bucket (still a PROXY, calibrated on pre-window data)


def bucket_edges(regressor: pd.Series, n_buckets: int = 5) -> np.ndarray:
    """Inner quantile edges that split ``regressor`` into ``n_buckets`` equal-count buckets."""
    x = regressor.dropna().to_numpy(float)
    return np.quantile(x, np.linspace(0, 1, n_buckets + 1)[1:-1])


def assign_bucket(regressor, edges: np.ndarray) -> np.ndarray:
    return np.searchsorted(np.asarray(edges, float), np.asarray(regressor, float), side="right")


def bucket_slopes(price: pd.Series, regressor: pd.Series, edges: np.ndarray, tz: str = "Europe/Berlin") -> dict:
    """Within-day OLS slope of price on the regressor, allowed to differ by regressor bucket.

    Both series are demeaned within each local day (as ``within_day_slope``). Model:
    p~ = sum_b slope_b * x~ * 1[bucket(x) = b]. Returns slopes in EUR/MWh per MW and per GW, the
    hour count per bucket, and the pooled slope for reference.
    """
    d = pd.concat({"p": price.astype(float), "x": regressor.astype(float)}, axis=1).dropna()
    idx = d.index.tz_convert(tz) if d.index.tz is not None else d.index
    day = pd.Index(idx.date)
    n_day = d.groupby(day)["p"].transform("size")
    keep = n_day.to_numpy() >= 12
    d, day = d[keep], day[keep]
    pm = (d["p"] - d.groupby(day)["p"].transform("mean").to_numpy()).to_numpy()
    xm = (d["x"] - d.groupby(day)["x"].transform("mean").to_numpy()).to_numpy()
    b = assign_bucket(d["x"].to_numpy(), edges)
    nb = len(edges) + 1
    X = np.column_stack([xm * (b == j) for j in range(nb)])
    coef, *_ = np.linalg.lstsq(X, pm, rcond=None)
    pooled = float((xm * pm).sum() / (xm * xm).sum())
    resid = pm - X @ coef
    r2 = 1.0 - float((resid ** 2).sum()) / float((pm ** 2).sum())
    return {"slopes_eur_mwh_per_mw": [float(c) for c in coef],
            "slopes_eur_mwh_per_gw": [float(c) * 1000 for c in coef],
            "hours_per_bucket": [int((b == j).sum()) for j in range(nb)],
            "edges_mw": [float(e) for e in edges], "pooled_slope_eur_mwh_per_mw": pooled,
            "within_r2": r2, "hours": int(len(d))}


def hourly_impact_series(regressor: pd.Series, edges: np.ndarray, slopes_eur_mwh_per_mw, fleet_mw: float) -> pd.Series:
    """k_t = slope(bucket of the hour's residual-load forecast) x fleet MW. Missing regressor -> pooled? No:
    missing values get the mean slope (labelled) so the series is complete."""
    sl = np.asarray(slopes_eur_mwh_per_mw, float)
    x = regressor.astype(float)
    b = assign_bucket(x.fillna(0.0).to_numpy(), edges)
    k = sl[b] * float(fleet_mw)
    k = np.where(x.isna().to_numpy(), float(sl.mean()) * float(fleet_mw), k)
    return pd.Series(k, index=regressor.index, name="k_eur_mwh_per_mw")

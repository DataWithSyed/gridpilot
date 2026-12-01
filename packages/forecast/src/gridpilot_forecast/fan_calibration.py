"""Online (causal) calibration of P10/P90 price fans at gate closure (v0.14.0; paper only).

The ML gate-closure fan under-covers: its P10-P90 band holds ~70-75 % of realised DE-LU
day-ahead prices instead of the nominal 80 %. This module widens/narrows each tail with an
additive margin that is updated after every scored delivery day, using only prices that are
already public at the next gate (all of D-1 is public at 12:00 on D-1).

Method: conformal *quantile tracking* (the "P" part of conformal PID control,
Angelopoulos, Candès & Tibshirani, "Conformal PID Control for Time Series Prediction",
NeurIPS 2023; a margin-space relative of adaptive conformal inference, Gibbs & Candès,
"Adaptive Conformal Inference Under Distribution Shift", NeurIPS 2021), applied at the
decision granularity: one margin per tail is fixed at each gate closure and used for all hours
of delivery day D; once day D's prices are public, the margin is updated with the share of
D's hours that fell outside the band *that was actually applied*:

    m_hi <- m_hi + lr * (share of hours with y > p90 + m_hi  -  alpha_hi)
    m_lo <- m_lo + lr * (share of hours with y < p10 - m_lo  -  alpha_lo)

with alpha = 0.10 per tail. ``lr`` is in EUR/MWh per scored day (tool choice; pre-declared 48 =
2 EUR/MWh per hour x 24; sensitivity 24 / 120). The quantile-tracking bound then applies to the
average daily miss share, i.e. to the coverage of the fans the agent really used. (A first
version updated the margin hour by hour inside the day against the raw fan; because misses are
strongly clustered within days, the applied start-of-day margins did not track the target -
coverage 0.772 / 0.751 / 0.708 for hourly lr 1 / 2 / 5 - so it was replaced before publishing.)

The P50 is never changed, so the locked cost-aware schedule is unaffected by construction; only
policies that read P10/P90 (quantile / water-value bids) can change.

No orders, no exchange connectivity.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

CALIBRATIONS = ("none", "quantile_tracking")


@dataclass
class OnlineFanCalibrator:
    lr: float = 48.0
    alpha_lo: float = 0.10
    alpha_hi: float = 0.10
    m_lo: float = 0.0
    m_hi: float = 0.0
    n_updates: int = 0
    history: list[dict] = field(default_factory=list, repr=False)

    def apply(self, fan: pd.DataFrame) -> pd.DataFrame:
        """Return a calibrated copy (P50 unchanged, tails kept on their side of P50)."""
        out = fan.copy()
        out["p90"] = np.maximum(fan["p90"].to_numpy(float) + self.m_hi, fan["p50"].to_numpy(float))
        out["p10"] = np.minimum(fan["p10"].to_numpy(float) - self.m_lo, fan["p50"].to_numpy(float))
        return out

    def update(self, fan: pd.DataFrame, realised: pd.Series, *, day: str | None = None) -> None:
        """Score one delivery day's *raw* fan with the margins in force for that day, then update once."""
        y = realised.reindex(fan.index).to_numpy(float)
        ok = np.isfinite(y)
        if not ok.any():
            self.history.append({"day": day, "m_lo": self.m_lo, "m_hi": self.m_hi, "n": 0})
            return
        cal = self.apply(fan)
        miss_hi = float(np.mean(y[ok] > cal["p90"].to_numpy(float)[ok]))
        miss_lo = float(np.mean(y[ok] < cal["p10"].to_numpy(float)[ok]))
        self.m_hi += self.lr * (miss_hi - self.alpha_hi)
        self.m_lo += self.lr * (miss_lo - self.alpha_lo)
        self.n_updates += 1
        self.history.append({"day": day, "m_lo": self.m_lo, "m_hi": self.m_hi, "n": int(ok.sum()),
                             "miss_lo": miss_lo, "miss_hi": miss_hi})


def make_calibrator(kind: str, lr: float = 48.0) -> OnlineFanCalibrator | None:
    if kind not in CALIBRATIONS:
        raise ValueError(f"fan calibration must be one of {CALIBRATIONS}")
    return None if kind == "none" else OnlineFanCalibrator(lr=lr)


def pinball(y: np.ndarray, q: np.ndarray, tau: float) -> float:
    d = y - q
    return float(np.mean(np.maximum(tau * d, (tau - 1) * d)))


def fan_scores(fans: dict[str, pd.DataFrame], prices: pd.Series) -> dict:
    """Coverage, tail miss rates, width and pinball loss of a dict of daily fans."""
    ys, lo, mid, hi = [], [], [], []
    for f in fans.values():
        y = prices.reindex(f.index).to_numpy(float)
        ok = np.isfinite(y)
        ys.append(y[ok]); lo.append(f["p10"].to_numpy(float)[ok])
        mid.append(f["p50"].to_numpy(float)[ok]); hi.append(f["p90"].to_numpy(float)[ok])
    y, l, m, h = (np.concatenate(v) for v in (ys, lo, mid, hi))
    return {
        "n_hours": int(len(y)),
        "coverage_p10_p90": float(np.mean((y >= l) & (y <= h))),
        "miss_below_p10": float(np.mean(y < l)),
        "miss_above_p90": float(np.mean(y > h)),
        "mean_width_eur_mwh": float(np.mean(h - l)),
        "pinball_p10": pinball(y, l, 0.10),
        "pinball_p50": pinball(y, m, 0.50),
        "pinball_p90": pinball(y, h, 0.90),
        "mae_p50_eur_mwh": float(np.mean(np.abs(y - m))),
    }

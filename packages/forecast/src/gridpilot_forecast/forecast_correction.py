"""Causal rolling correction of day-ahead forecast bias (v0.30.0).

Errors are always measured against the original (uncorrected) P50, so corrections do not feed back
into their own estimate. Only delivery days strictly before the target day whose prices are fully
visible are used. The same hourly correction is added to P10, P50 and P90, preserving the width and
order of the fan.

Modes:
  hourly: mean error for each Europe/Berlin clock hour
  shape:  hourly correction recentred so the target day's mean forecast is unchanged
  level:  one correction, the mean of daily mean errors

Paper trading only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

CORRECTIONS = ("none", "hourly", "shape", "level")
TZ = "Europe/Berlin"


def _utc(s: pd.Series) -> pd.Series:
    out = s.astype(float).copy()
    idx = pd.DatetimeIndex(out.index)
    if idx.tz is None:
        raise ValueError("timestamps must be timezone-aware")
    out.index = idx.tz_convert("UTC")
    return out


class ForecastCorrector:
    def __init__(self, mode: str = "hourly", lookback_days: int = 60, min_days: int = 10,
                 weight: float = 1.0):
        if mode not in CORRECTIONS or mode == "none":
            raise ValueError("mode must be hourly, shape or level")
        ForecastCorrector.validate(mode, lookback_days, min_days, weight)
        self.mode = mode
        self.lookback_days = int(lookback_days)
        self.min_days = int(min_days)
        self.weight = float(weight)
        self.pending: dict[str, pd.Series] = {}
        self.errors: dict[str, np.ndarray] = {}
        self.levels: dict[str, float] = {}
        self.log: list[dict] = []

    @staticmethod
    def validate(mode, lookback_days, min_days, weight) -> None:
        if mode not in CORRECTIONS:
            raise ValueError(f"forecast_correction must be one of {CORRECTIONS}")
        for name, v in (("forecast_correction_days", lookback_days), ("forecast_correction_min_days", min_days)):
            if isinstance(v, bool) or int(v) != v or int(v) < 1:
                raise ValueError(f"{name} must be a positive integer")
        if int(min_days) > int(lookback_days):
            raise ValueError("forecast_correction_min_days cannot exceed forecast_correction_days")
        if not (0.0 <= float(weight) <= 1.0):
            raise ValueError("forecast_correction_weight must be in [0, 1]")

    def record(self, day: str, p50: pd.Series) -> None:
        if len(p50):
            self.pending[str(day)] = _utc(p50)

    def _resolve(self, day: str, visible: pd.Series) -> None:
        vis = None
        for d in sorted(self.pending):
            if d >= day:
                continue
            f = self.pending[d]
            if vis is None:
                vis = _utc(visible) if len(visible) else pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
            actual = vis.reindex(f.index).to_numpy(float) if len(vis) else np.full(len(f), np.nan)
            if not np.isfinite(actual).all():
                continue
            err = actual - f.to_numpy(float)
            del self.pending[d]
            if not np.isfinite(err).all():
                continue
            hours = f.index.tz_convert(TZ).hour.to_numpy()
            vec = np.full(24, np.nan)
            for h in range(24):
                m = hours == h
                if m.any():
                    vec[h] = err[m].mean()  # repeated autumn hour: one observation for that day
            self.errors[d] = vec
            self.levels[d] = float(err.mean())

    def correct(self, day: str, fan: pd.DataFrame, visible: pd.Series) -> pd.DataFrame:
        day = str(day)
        first = (pd.Timestamp(day) - pd.Timedelta(days=self.lookback_days)).strftime("%Y-%m-%d")
        for d in list(self.pending):
            if d < first:
                del self.pending[d]
        self._resolve(day, visible)
        for d in list(self.errors):
            if d < first:
                del self.errors[d]
                del self.levels[d]
        used = sorted(d for d in self.errors if first <= d < day)
        entry = {"delivery_day": day, "n_days": len(used), "last_scored_day": used[-1] if used else None,
                 "applied": False, "mean_abs_correction": 0.0}
        self.log.append(entry)
        if len(used) < self.min_days or self.weight == 0.0 or fan.empty:
            return fan
        mat = np.vstack([self.errors[d] for d in used])
        counts = np.isfinite(mat).sum(axis=0)
        level = float(np.mean([self.levels[d] for d in used]))
        hourly = np.divide(np.nansum(mat, axis=0), counts, out=np.full(24, level), where=counts > 0)
        idx = pd.DatetimeIndex(fan.index)
        if idx.tz is None:
            raise ValueError("timestamps must be timezone-aware")
        c = hourly[idx.tz_convert(TZ).hour.to_numpy()] if self.mode != "level" else np.full(len(fan), level)
        if self.mode == "shape":
            finite = np.isfinite(fan["p50"].to_numpy(float))
            c = c - (float(c[finite].mean()) if finite.any() else 0.0)
        c = self.weight * c
        out = fan.copy()
        for col in ("p10", "p50", "p90"):
            out[col] = out[col].astype(float) + c
        entry.update(applied=True, mean_abs_correction=float(np.abs(c).mean()))
        return out

"""Gate-closure forecasters for the paper simulator (v0.12.0; paper trading only).

Two pieces:

* :func:`published_history` - the price history that is *public* at a day-ahead gate
  closure. At 12:00 Europe/Berlin on D-1 the SDAC results for every hour of D-1 have been
  public since ~12:45 on D-2, so the whole of D-1 may be used (this is the information set
  stated in docs/METHODOLOGY.md). Hours of D are never included.
* :class:`MLGateForecaster` - the published ML forecaster (LEAR-lite + quantile GBM
  ensemble with Energy-Charts TSO day-ahead fundamentals and rolling CQR; 90-day lookback,
  weekly refits) behind a ``fan(history, hours) -> DataFrame[p10, p50, p90]`` interface, so
  the simulator can lock its cost-aware schedule on it at gate closure.

No orders, no exchange connectivity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from gridpilot_forecast.forecaster import WalkForwardQuantileForecast
from gridpilot_forecast.fundamentals import build_fundamentals_panels, load_fundamentals, slice_window

INFO_SETS = ("strict", "published")


def _berlin(ts) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("Europe/Berlin") if t.tzinfo is None else t.tz_convert("Europe/Berlin")


def delivery_start_for_gate(gate_ts) -> pd.Timestamp:
    """Midnight (Europe/Berlin) that starts the delivery day locked at this gate closure."""
    d = _berlin(gate_ts).date() + pd.Timedelta(days=1)  # calendar arithmetic: DST-safe
    return pd.Timestamp(d).tz_localize("Europe/Berlin")


def published_history(prices: pd.Series, gate_ts, info_set: str = "published") -> pd.Series:
    """Prices visible to the agent at gate closure ``gate_ts``.

    ``strict``: delivery hours strictly before ``gate_ts`` (pre-0.12 simulator behaviour;
    hides D-1 12:00-23:00 although those prices are public).
    ``published``: all delivery hours before the start of D (= the whole of D-1).
    """
    if info_set not in INFO_SETS:
        raise ValueError(f"info_set must be one of {INFO_SETS}")
    idx = pd.DatetimeIndex([_berlin(t) for t in prices.index])
    s = pd.Series(prices.to_numpy(), index=idx)
    cut = _berlin(gate_ts) if info_set == "strict" else delivery_start_for_gate(gate_ts)
    return s.loc[s.index < cut]


def fundamentals_from_cache(cache: Path | str, start: str | None = None,
                            end: str | None = None) -> dict[str, pd.DataFrame]:
    """Day x hour fundamentals panels (TSO day-ahead load/solar/wind forecasts) from the
    Energy-Charts cache. These forecasts are published before SDAC gate closure on D-1."""
    raw = load_fundamentals(cache)
    if start or end:
        raw = slice_window(raw, start or str(raw.index.min().date()), end or str(raw.index.max().date()))
    return build_fundamentals_panels(raw)


@dataclass
class MLGateForecaster:
    """ML P10/P50/P90 fan for the delivery hours of D, built at gate closure on D-1."""

    fundamentals: dict | None = field(default=None, repr=False)
    lookback_days: int = 90  # same as the published 12-month batch run
    refit_every_days: int = 7
    calibrate: bool = True
    _fc: WalkForwardQuantileForecast | None = field(default=None, repr=False)
    n_calls: int = 0

    def __post_init__(self) -> None:
        self._fc = WalkForwardQuantileForecast(
            lookback_days=self.lookback_days, refit_every_days=self.refit_every_days,
            use_fundamentals=self.fundamentals is not None, calibrate=self.calibrate,
            calibrator_kind="rolling", fundamentals=self.fundamentals)

    def fan(self, history: pd.Series, hours: pd.DatetimeIndex) -> pd.DataFrame:
        if len(hours) == 0:
            return pd.DataFrame(columns=["p10", "p50", "p90"], dtype=float)
        hist = history.dropna()
        last_day = _berlin(hist.index[-1]).date() if len(hist) else None
        first = _berlin(hours[0]).date()
        if last_day is not None and last_day >= first:
            raise AssertionError("look-ahead: history reaches into the delivery day")
        q = self._fc.forecast_day(hist, pd.DatetimeIndex(hours))
        self.n_calls += 1
        p10, p50, p90 = (np.asarray(q[k], float) for k in (0.10, 0.50, 0.90))
        lo, hi = np.minimum(p10, p50), np.maximum(p90, p50)  # keep the fan ordered
        return pd.DataFrame({"p10": lo, "p50": p50, "p90": hi}, index=hours)

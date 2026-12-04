"""Fill-learned shading of schedule-anchored gate-closure bids (v0.16.0; paper trading only, no orders).

Plan item 1 remainder: "bid placement learned from realised fills (causal only)".

The cost-aware lock commits the P50 LP schedule as price-taking volume: a planned charge is
bought at any clearing price, a planned discharge sold at any price. A *schedule-anchored* bid
keeps the same volumes but puts a limit on them, scaled by the hour's own forecast spread:

    planned charge     buy  limit = P50 + k * (P90 - P50)
    planned discharge  sell limit = P50 - k * (P50 - P10)

``k = inf`` reproduces the lock exactly (every planned MW fills); ``k = 0`` only fills when the
realised price is at least as good as the forecast median; hours without planned volume are not
offered (no tail steps; tool choice so the arms differ only in the shade).

``FillLearner`` picks ``k`` at each gate closure from a pre-declared grid by replaying the last
``lookback_days`` *public* delivery days (realised DA prices published, i.e. at or before D-1
under the ``published`` information set) with their own stored fan, locked plan and the
realised start-of-day SoC, clearing the shaded curves against the realised prices (price-taker
assumption: a 1 MW bid does not move the SDAC price; ASSUMED) and scoring net cash after fee,
slippage and wear. Energy left in (or missing from) the battery at the end of the replayed day
relative to the lock replay is valued at ``eta_discharge x`` the day's median realised price
(ASSUMED tool choice), so a shade that skips a discharge is not rewarded for "saving" energy for
free. Ties prefer the larger ``k`` (closer to the lock). Fewer than ``min_days`` scored days ->
the lock (``k = inf``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.battery import BatteryConfig, BatteryState, apply_dispatch
from gridpilot_core.strategy import Decision
from gridpilot_forecast.bid_curves import BidStep, HourBidCurve

DEFAULT_SHADE_GRID = (0.0, 0.25, 0.5, 1.0, 2.0, 4.0, math.inf)
_EPS = 1e-12


def build_shaded_anchored_curves(
    fan: pd.DataFrame,
    plan: dict[pd.Timestamp, Decision],
    k: float,
    power_mw: float,
) -> dict[pd.Timestamp, HourBidCurve]:
    """One curve per fan hour: the planned (netted) volume with a fan-scaled limit."""
    if not (k >= 0):
        raise ValueError("shade k must be >= 0 (math.inf = price-taking lock)")
    curves: dict[pd.Timestamp, HourBidCurve] = {}
    for ts in fan.index:
        d = plan.get(ts, Decision())
        net = float(d.charge_mw) - float(d.discharge_mw)
        p10, p50, p90 = (float(fan.at[ts, c]) for c in ("p10", "p50", "p90"))
        up, dn = max(0.0, p90 - p50), max(0.0, p50 - p10)
        buy: tuple[BidStep, ...] = ()
        sell: tuple[BidStep, ...] = ()
        if net > _EPS:
            lim = math.inf if math.isinf(k) else p50 + k * up
            buy = (BidStep(lim, min(net, power_mw)),)
        elif net < -_EPS:
            lim = -math.inf if math.isinf(k) else p50 - k * dn
            sell = (BidStep(lim, min(-net, power_mw)),)
        curves[ts] = HourBidCurve(ts=ts, buy_steps=buy, sell_steps=sell, note=f"anchored_k{k:g}")
    return curves


def replay_day(
    curves: dict[pd.Timestamp, HourBidCurve],
    prices: pd.Series,
    battery: BatteryConfig,
    soc: float,
    costs: ExecutionCosts,
    *,
    dt_h: float = 1.0,
) -> tuple[float, float, float]:
    """Clear curves against realised prices from ``soc``; return (net cash, end SoC, throughput MWh).

    Net cash = market cash - (fee + slippage + wear) x throughput, the simulator's net objective.
    """
    st = BatteryState(soc=float(soc))
    cash = thr = 0.0
    add = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    for ts, px in prices.items():
        c = curves.get(ts)
        if c is None or not np.isfinite(px):
            continue
        ch, dis = c.accepted_volume(float(px))
        st, gin, gout = apply_dispatch(battery, st, charge_mw=ch, discharge_mw=dis, dt_h=dt_h)
        cash += float(px) * (gout - gin) - add * (gin + gout)
        thr += gin + gout
    return float(cash), float(st.soc), float(thr)


@dataclass
class DayRecord:
    day: str
    fan: pd.DataFrame
    plan: dict[pd.Timestamp, Decision]
    start_soc: float | None = None


@dataclass
class FillLearner:
    """Causal follow-the-leader over a shade grid, scored on replayed public delivery days."""

    battery: BatteryConfig
    costs: ExecutionCosts
    grid: tuple[float, ...] = DEFAULT_SHADE_GRID
    lookback_days: int = 60
    min_days: int = 10
    records: dict[str, DayRecord] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)
    _scores: dict[str, dict[float, float]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not self.grid or any(not (k >= 0) for k in self.grid):
            raise ValueError("grid needs shades >= 0")
        if math.inf not in self.grid:
            raise ValueError("grid must contain math.inf (the lock) as the reference arm")

    def record_plan(self, day: str, fan: pd.DataFrame, plan: dict[pd.Timestamp, Decision]) -> None:
        self.records[day] = DayRecord(day=day, fan=fan[["p10", "p50", "p90"]].copy(),
                                      plan={t: plan[t] for t in fan.index if t in plan})

    def record_start_soc(self, day: str, soc: float) -> None:
        if day in self.records and self.records[day].start_soc is None:
            self.records[day].start_soc = float(soc)

    def _score_day(self, rec: DayRecord, prices: pd.Series) -> dict[float, float]:
        px = prices.reindex(rec.fan.index)
        if px.isna().any() or rec.start_soc is None:
            return {}
        out = {}
        lock_cash, lock_soc, _ = replay_day(build_shaded_anchored_curves(rec.fan, rec.plan, math.inf, self.battery.power_mw),
                                            px, self.battery, rec.start_soc, self.costs)
        value = self.battery.eta_discharge * float(px.median())  # ASSUMED value of stored energy (EUR/MWh of SoC)
        for k in self.grid:
            if math.isinf(k):
                out[k] = lock_cash
                continue
            cash, soc, _ = replay_day(build_shaded_anchored_curves(rec.fan, rec.plan, k, self.battery.power_mw),
                                      px, self.battery, rec.start_soc, self.costs)
            out[k] = cash + (soc - lock_soc) * self.battery.energy_mwh * value
        return out

    def choose(self, delivery_day: str, seen: pd.Series) -> float:
        """Shade for ``delivery_day`` using only days whose prices are all in ``seen`` (public now)."""
        last_public = seen.index.max() if len(seen) else None
        eligible = sorted(d for d, r in self.records.items()
                          if d < delivery_day and last_public is not None and r.fan.index.max() <= last_public
                          and r.start_soc is not None)
        for d in eligible:
            if d not in self._scores:
                self._scores[d] = self._score_day(self.records[d], seen)
        window = [d for d in eligible if self._scores.get(d)][-self.lookback_days:]
        if len(window) < self.min_days:
            k, totals = math.inf, {}
        else:
            totals = {k: float(np.mean([self._scores[d][k] for d in window])) for k in self.grid}
            best = max(totals.values())
            # tie (within 1 cent/day) -> the largest shade, i.e. the one closest to the lock
            k = max(kk for kk, v in totals.items() if v >= best - 0.01)
        self.log.append({"delivery_day": delivery_day, "k": None if math.isinf(k) else k, "n_days": len(window),
                         "source": "learned" if totals else "lock_fallback",
                         "mean_eur_per_day": {("inf" if math.isinf(kk) else f"{kk:g}"): round(v, 3) for kk, v in totals.items()}})
        return k

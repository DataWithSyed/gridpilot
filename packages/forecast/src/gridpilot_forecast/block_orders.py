"""Spread-aware placement: the locked P50 schedule as one SDAC linked block family (v0.17.0).

Paper trading only. This module builds and *simulates* block orders; it never sends an order.

Plan item 1 remainder ("spread-aware placement: block / linked orders on the charge-discharge
price difference"). v0.16.0 showed that per-hour limits break charge/discharge pairs: an hour's
charge fills while the matching discharge does not, or the reverse. A battery earns the
*spread*, so the natural exchange product is a linked block family that executes the whole
cycle or nothing.

Market rules used (cited, not invented):

* EUPHEMIA public description (NEMO Committee), section 5.4. A block order has a sense, one
  price limit, a set of periods with per-period volumes and a minimum acceptance ratio (MAR).
  It is accepted only if it is in or at the money: for a sell block, the volume-weighted
  clearing price is >= the limit. Section 5.4.1, linked blocks: a child can be accepted only if
  its parent is; an out-of-the-money parent can be accepted when its accepted children's
  surplus compensates its loss; an out-of-the-money leaf child can never be accepted.
* EPEX SPOT Operational Rules (version 16 April 2025), Title 1: block orders carry one price
  and per-expiry quantities, with MAR between 0.01 and 1. Linked families need a Smart and Big
  Block (SAB) portfolio. EPEX "Block parameters" (13 Dec 2023): DE-LU allows up to 10 linked
  families per SAB portfolio and up to 7 blocks per family.
* SDAC harmonised clearing price limits (HMMCP, ACER Decision 02/2026 Annex I; NEMO Committee
  note of 7 May 2026): +4,000 EUR/MWh maximum; minimum -500 EUR/MWh, lowered to -600 EUR/MWh
  from delivery day 29 May 2026.

The family built from a locked plan (MAR = 1, fill-or-kill):

    parent = BUY block on the planned net charge hours (volumes = plan), limit L_c
    child  = SELL block on the planned net discharge hours (volumes = plan), limit L_d

With L_d = ``sell_floor`` and L_c = (L_d * V_d - M) / V_c, the family surplus at the realised
prices is

    S_fam = sum_d v_d (p_d - L_d) + sum_c v_c (L_c - p_c) = cash_plan - M,

so the whole cycle executes iff the planned cycle's market cash at the realised prices covers
the margin M = ``margin_mult`` x (fee + slippage + wear) x (V_c + V_d), and the discharge block
itself is in the money (volume-weighted discharge price >= L_d). The parent alone executes iff
it is in the money by itself (volume-weighted charge price <= L_c), which is a cheap or negative
charge that is kept in the battery.

ASSUMED (labelled in every result): price taker (a 1 MW family does not move the DE-LU price),
no paradoxically rejected blocks (EUPHEMIA can reject in-the-money blocks), hourly blocks
cleared against the hourly mean of the 15-minute DA prices, and acceptance known at DA
publication (about 12:57 D-1), so tomorrow's schedule is updated then. That is not lookahead:
the exchange decides the blocks with the same prices.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.strategy import Decision

SDAC_MAX_PRICE = 4000.0
_EPS = 1e-9


def sdac_min_price(delivery_day: str | pd.Timestamp) -> float:
    """Harmonised minimum clearing price for a delivery day (EUR/MWh)."""
    d = pd.Timestamp(str(delivery_day)[:10])
    return -600.0 if d >= pd.Timestamp("2026-05-29") else -500.0


@dataclass(frozen=True)
class BlockOrder:
    name: str
    sense: str  # "buy" | "sell"
    limit: float  # EUR/MWh: max price for buy, min price for sell
    volumes: dict  # ts -> MW (>= 0) for 60-minute periods
    mar: float = 1.0  # minimum acceptance ratio; only fill-or-kill (1.0) is simulated here

    def __post_init__(self) -> None:
        if self.sense not in ("buy", "sell"):
            raise ValueError("sense must be 'buy' or 'sell'")
        if any(v < 0 for v in self.volumes.values()):
            raise ValueError("block volumes must be >= 0")
        if self.mar != 1.0:
            raise ValueError("only fill-or-kill blocks (MAR = 1) are simulated")

    @property
    def volume_mwh(self) -> float:
        return float(sum(self.volumes.values()))

    def surplus(self, prices: pd.Series) -> float:
        """Economic surplus at the given clearing prices (EUR); >= 0 means in or at the money."""
        s = 0.0
        for ts, v in self.volumes.items():
            p = float(prices.loc[ts])
            s += v * ((p - self.limit) if self.sense == "sell" else (self.limit - p))
        return float(s)

    def vwap(self, prices: pd.Series) -> float:
        vol = self.volume_mwh
        return float(sum(v * float(prices.loc[t]) for t, v in self.volumes.items()) / vol) if vol > _EPS else float("nan")


@dataclass
class SpreadFamily:
    delivery_day: str
    parent: BlockOrder  # buy (charge)
    child: BlockOrder  # sell (discharge)
    margin_eur: float
    limits_clipped: bool = False
    meta: dict = field(default_factory=dict)


def clear_linked_pair(parent: BlockOrder, child: BlockOrder, prices: pd.Series) -> dict:
    """Price-taking acceptance of a two-block linked family (MAR = 1).

    Feasible outcomes (EUPHEMIA 5.4.1): none; parent only (parent in the money); parent + child
    (child in the money and family surplus >= 0). The welfare-maximising feasible outcome is
    chosen; ties prefer accepting more. No paradoxical rejection is modelled (ASSUMED).
    """
    sp, sc = parent.surplus(prices), child.surplus(prices)
    options = [("none", 0.0)]
    if sp >= -_EPS:
        options.append(("parent_only", sp))
    if sc >= -_EPS and sp + sc >= -_EPS:
        options.append(("both", sp + sc))
    rank = {"none": 0, "parent_only": 1, "both": 2}
    outcome, surplus = max(options, key=lambda o: (round(o[1], 9), rank[o[0]]))
    return {"outcome": outcome, "parent_surplus": sp, "child_surplus": sc, "family_surplus": sp + sc,
            "accepted_surplus": surplus, "charge_vwap": parent.vwap(prices), "discharge_vwap": child.vwap(prices)}


def _net(dec: Decision) -> float:
    return float(dec.charge_mw) - float(dec.discharge_mw)


def build_spread_family(
    plan: dict[pd.Timestamp, Decision],
    hours: pd.DatetimeIndex,
    costs: ExecutionCosts,
    *,
    margin_mult: float = 1.0,
    sell_floor: float = 0.0,
    delivery_day: str | None = None,
) -> SpreadFamily | None:
    """Turn one delivery day's locked plan into a linked BUY(parent) -> SELL(child) family.

    Returns None when the plan has no charge or no discharge volume. The caller then keeps the
    price-taking lock for that day, because a lone block cannot express a spread.
    """
    if margin_mult < 0:
        raise ValueError("margin_mult must be >= 0")
    ch, dis = {}, {}
    for ts in hours:
        n = _net(plan.get(ts, Decision()))
        if n > _EPS:
            ch[ts] = n
        elif n < -_EPS:
            dis[ts] = -n
    vc, vd = sum(ch.values()), sum(dis.values())
    if vc <= _EPS or vd <= _EPS:
        return None
    day = delivery_day or str(pd.Timestamp(hours[0]).date())
    per_mwh = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    margin = margin_mult * per_mwh * (vc + vd)
    lo = sdac_min_price(day)
    l_d = float(np.clip(sell_floor, lo, SDAC_MAX_PRICE))
    l_c_raw = (l_d * vd - margin) / vc
    l_c = float(np.clip(l_c_raw, lo, SDAC_MAX_PRICE))
    return SpreadFamily(
        delivery_day=day,
        parent=BlockOrder(f"{day}_charge", "buy", l_c, ch),
        child=BlockOrder(f"{day}_discharge", "sell", l_d, dis),
        margin_eur=float(margin),
        limits_clipped=bool(abs(l_c - l_c_raw) > 1e-9),
        meta={"v_charge_mwh": vc, "v_discharge_mwh": vd, "sell_floor": l_d, "charge_limit": l_c,
              "margin_mult": margin_mult, "per_mwh_cost": per_mwh},
    )


def apply_outcome(family: SpreadFamily, outcome: str) -> dict[pd.Timestamp, Decision]:
    """Physical schedule for the family's hours after clearing: the accepted blocks' volumes only.

    Hours of the day without net planned volume are not in the family and stay idle, as in the lock.
    """
    out = {}
    for ts in set(family.parent.volumes) | set(family.child.volumes):
        c = family.parent.volumes.get(ts, 0.0) if outcome in ("parent_only", "both") else 0.0
        d = family.child.volumes.get(ts, 0.0) if outcome == "both" else 0.0
        out[ts] = Decision(charge_mw=c, discharge_mw=d, note=f"sim_spread_block_{outcome}")
    return out

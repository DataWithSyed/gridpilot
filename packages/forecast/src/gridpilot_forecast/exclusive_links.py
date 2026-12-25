"""Exclusive Links block family: several candidate cycles per day, the exchange keeps the best one (v0.18.0).

Paper trading only. This module builds and *simulates* block orders; it never sends an order.

v0.17.0 submitted the locked P50 cycle as one linked family. The exchange could only accept or
reject that single cycle, so the gain was a loss-day filter. When the forecast puts the cycle in
the wrong hours, the block still executes the wrong cycle. EPEX SPOT's **Exclusive Links** family
lets a portfolio offer several alternatives and leaves the choice to the coupling algorithm.

Market rules used (cited, not invented):

* EUPHEMIA public description (NEMO Committee, 18 Dec 2025), s.5.4 block orders (sense, one price
  limit, per-period volumes, MAR; out-of-the-money blocks are rejected), s.5.4.1 linked blocks (a
  child needs its parent; an out-of-the-money parent can be saved by its accepted children's
  surplus; an out-of-the-money leaf child is never accepted), s.5.4.2 exclusive groups (sum of
  acceptance ratios <= 1, so with MAR = 1 at most one block is accepted; the algorithm picks the
  valid combination that maximises economic surplus).
* EPEX SPOT Operational Rules (16 April 2025), Title 1 s.3 "Exclusive Links": a set of block orders
  that combines exclusive block orders and child block orders; a child is linked to exactly one
  exclusive block and cannot be a parent. SDAC auction parameters (same document): at most 3
  Exclusive Links families per portfolio and market area, 24 exclusive blocks per family, 25
  children per exclusive parent, **1 period per child**, 200 children per portfolio and area.
  EPEX press release, 12 Sep 2024: Exclusive Links released on the SDAC-coupled EPEX auctions.
* SDAC price limits as in ``block_orders`` (+4,000; -500, -600 from delivery 29 May 2026).

The family built per delivery day (all blocks MAR = 1):

    for each candidate plan k (distinct, two-sided):
        exclusive parent k = BUY block on k's net charge hours (volumes = plan), limit L_c,k
        children of k      = one SELL block per net discharge hour (1 period each), limit L_d

with L_d = ``sell_floor`` and L_c,k = (L_d V_d,k - M_k) / V_c,k, M_k = m (fee + slip + wear)
(V_c,k + V_d,k). If all children of k are in the money, the value of alternative k at the realised
prices is its market cash minus M_k (tested), so with m = 1 the exchange picks the candidate with
the best *net* cash and accepts nothing when every candidate loses money net of costs.

Single-period children are a rule of the product, and they make discharge hours separable: a
child whose hour clears below L_d is dropped while its parent and the other children execute.
The energy then stays in the battery. If that later makes a planned charge hour infeasible, the
simulator clips the physical action (counted and reported as an imbalance proxy).

ASSUMED (labelled in every result): price taker, no paradoxically rejected blocks, hourly blocks
against the hourly mean of the 15-minute DA prices, no extra SAB fee, acceptance known at DA
publication (about 12:57 D-1; the exchange decides with the same prices, so not lookahead).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.strategy import Decision

from gridpilot_forecast.block_orders import SDAC_MAX_PRICE, BlockOrder, sdac_min_price

_EPS = 1e-9

# EPEX SPOT Operational Rules (16 Apr 2025), SDAC auction parameters for Exclusive Links
MAX_EXCLUSIVE_PER_FAMILY = 24
MAX_CHILDREN_PER_PARENT = 25
MAX_CHILDREN_PER_PORTFOLIO = 200

DEFAULT_CANDIDATES = ("lock", "early", "late", "p10", "p90", "one_cycle")

# v0.22.0: expanded candidate generators (all built from the gate-closure fan, no later information)
EXTENDED_CANDIDATES = ("early2", "late2", "p25", "p75", "vol_hi", "vol_lo", "two_cycle")
KNOWN_CANDIDATES = DEFAULT_CANDIDATES + EXTENDED_CANDIDATES
CANDIDATE_PRESETS = {
    "lock": ("lock",),
    "all6": DEFAULT_CANDIDATES,
    "shift": DEFAULT_CANDIDATES + ("early2", "late2"),
    "quantile": DEFAULT_CANDIDATES + ("p25", "p75"),
    "vol": DEFAULT_CANDIDATES + ("vol_hi", "vol_lo"),
    "ext13": DEFAULT_CANDIDATES + EXTENDED_CANDIDATES,
}
VOL_SCALE_HI, VOL_SCALE_LO = 1.5, 0.75
# throughput caps in multiples of usable energy (one EFC = 2 E of grid throughput)
THROUGHPUT_CAP_EFC = {"one_cycle": 1.0, "two_cycle": 2.0}


def resolve_candidates(spec) -> tuple:
    """Preset name, comma list (presets and names may be mixed) or sequence -> ordered unique tuple.

    'lock' is always put first so ties and duplicates resolve to the lock. Raises on unknown names
    or if the list exceeds the EPEX cap of 24 exclusive blocks per family.
    """
    items = [x.strip() for x in spec.split(",")] if isinstance(spec, str) else list(spec)
    out = ["lock"]
    for it in items:
        if not it:
            continue
        names = CANDIDATE_PRESETS.get(it, (it,))
        for n in names:
            if n not in KNOWN_CANDIDATES:
                raise ValueError(f"unknown candidate {n!r}; known: {KNOWN_CANDIDATES}, presets: {tuple(CANDIDATE_PRESETS)}")
            if n not in out:
                out.append(n)
    if len(out) > MAX_EXCLUSIVE_PER_FAMILY:
        raise ValueError(f"{len(out)} candidates exceed {MAX_EXCLUSIVE_PER_FAMILY} exclusive blocks per family")
    return tuple(out)


@dataclass
class LinkAlternative:
    name: str
    parent: BlockOrder  # exclusive BUY block (charge hours)
    children: list  # single-period SELL blocks (one per discharge hour)
    margin_eur: float
    limits_clipped: bool = False

    @property
    def hours(self) -> set:
        return set(self.parent.volumes) | {t for c in self.children for t in c.volumes}


@dataclass
class ExclusiveLinksFamily:
    delivery_day: str
    alternatives: list
    meta: dict = field(default_factory=dict)

    @property
    def hours(self) -> list:
        out = set()
        for a in self.alternatives:
            out |= a.hours
        return sorted(out)


def _net(dec: Decision | None) -> float:
    if dec is None:
        return 0.0
    return float(dec.charge_mw) - float(dec.discharge_mw)


def plan_signature(plan: dict, hours: pd.DatetimeIndex, ndigits: int = 6) -> tuple:
    return tuple(round(_net(plan.get(t)), ndigits) for t in hours)


def build_alternative(
    name: str,
    plan: dict,
    hours: pd.DatetimeIndex,
    costs: ExecutionCosts,
    *,
    margin_mult: float = 1.0,
    sell_floor: float = 0.0,
    delivery_day: str | None = None,
) -> LinkAlternative | None:
    """One exclusive parent (BUY on net charge hours) plus one single-period SELL child per discharge hour."""
    if margin_mult < 0:
        raise ValueError("margin_mult must be >= 0")
    ch, dis = {}, {}
    for ts in hours:
        n = _net(plan.get(ts))
        if n > _EPS:
            ch[ts] = n
        elif n < -_EPS:
            dis[ts] = -n
    vc, vd = sum(ch.values()), sum(dis.values())
    if vc <= _EPS or vd <= _EPS:
        return None
    if len(dis) > MAX_CHILDREN_PER_PARENT:
        raise ValueError(f"{name}: {len(dis)} discharge hours exceed {MAX_CHILDREN_PER_PARENT} children per parent")
    day = delivery_day or str(pd.Timestamp(hours[0]).date())
    per_mwh = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    margin = margin_mult * per_mwh * (vc + vd)
    lo = sdac_min_price(day)
    l_d = float(np.clip(sell_floor, lo, SDAC_MAX_PRICE))
    l_c_raw = (l_d * vd - margin) / vc
    l_c = float(np.clip(l_c_raw, lo, SDAC_MAX_PRICE))
    parent = BlockOrder(f"{day}_{name}_charge", "buy", l_c, ch)
    children = [BlockOrder(f"{day}_{name}_dis_{pd.Timestamp(t).hour:02d}", "sell", l_d, {t: v}) for t, v in dis.items()]
    return LinkAlternative(name, parent, children, float(margin), bool(abs(l_c - l_c_raw) > 1e-9))


def build_exclusive_links(
    plans: dict,
    hours: pd.DatetimeIndex,
    costs: ExecutionCosts,
    *,
    margin_mult: float = 1.0,
    sell_floor: float = 0.0,
    delivery_day: str | None = None,
) -> ExclusiveLinksFamily | None:
    """Exclusive Links family from candidate plans (dict name -> plan, in priority order).

    Identical schedules are submitted once (the first name is kept); one-sided plans are skipped
    because a lone block cannot express a spread. Returns None when no candidate is two-sided.
    Raises if the family would break the EPEX SDAC limits.
    """
    seen, alts, dupes, one_sided = {}, [], {}, []
    for name, plan in plans.items():
        sig = plan_signature(plan, hours)
        if sig in seen:
            dupes[name] = seen[sig]
            continue
        alt = build_alternative(name, plan, hours, costs, margin_mult=margin_mult, sell_floor=sell_floor,
                                delivery_day=delivery_day)
        if alt is None:
            one_sided.append(name)
            continue
        seen[sig] = name
        alts.append(alt)
    if not alts:
        return None
    if len(alts) > MAX_EXCLUSIVE_PER_FAMILY:
        raise ValueError(f"{len(alts)} exclusive blocks exceed {MAX_EXCLUSIVE_PER_FAMILY}")
    n_children = sum(len(a.children) for a in alts)
    if n_children > MAX_CHILDREN_PER_PORTFOLIO:
        raise ValueError(f"{n_children} children exceed {MAX_CHILDREN_PER_PORTFOLIO} per portfolio")
    day = delivery_day or str(pd.Timestamp(hours[0]).date())
    return ExclusiveLinksFamily(day, alts, meta={"duplicates": dupes, "one_sided": one_sided,
                                                 "n_children": n_children, "margin_mult": margin_mult,
                                                 "sell_floor": sell_floor})


def impacted_prices(alt: LinkAlternative, prices: pd.Series, impact_eur_mwh_per_mw: float = 0.0) -> pd.Series:
    """Clearing prices alternative ``alt`` would see with its own volume in the curve (v0.19.0).

    Linear own-volume impact: p'_h = p_h + k q_h with q_h = +parent volume on charge hours and
    -child volume on discharge hours (a buy lifts, a sell depresses the price). k = 0 returns the
    prices unchanged (price taker). Parent and child hours are disjoint by construction (net plan),
    so one series per alternative is exact for this linear model. A dropped child takes its volume
    out of the curve; its own surplus is judged at its impacted price, which is the price it would
    clear at if accepted.
    """
    series = not np.isscalar(impact_eur_mwh_per_mw) and not isinstance(impact_eur_mwh_per_mw, (int, float))
    if series:
        ks = pd.Series(impact_eur_mwh_per_mw, dtype=float)
        if (ks.dropna() < 0).any():
            raise ValueError("impact_eur_mwh_per_mw must be >= 0")
    elif impact_eur_mwh_per_mw < 0:
        raise ValueError("impact_eur_mwh_per_mw must be >= 0")
    p = prices.astype(float).copy()
    if not series and impact_eur_mwh_per_mw == 0:
        return p

    def k_at(t):
        # v0.21.0: per-hour k (slope by residual-load bucket); a missing hour falls back to the mean k
        if not series:
            return float(impact_eur_mwh_per_mw)
        return float(ks.loc[t]) if t in ks.index and np.isfinite(ks.loc[t]) else float(ks.mean())
    for t, v in alt.parent.volumes.items():
        p.loc[t] = p.loc[t] + k_at(t) * v
    for c in alt.children:
        for t, v in c.volumes.items():
            p.loc[t] = p.loc[t] - k_at(t) * v
    return p


def clear_exclusive_links(family: ExclusiveLinksFamily, prices: pd.Series, *,
                          impact_eur_mwh_per_mw: float = 0.0) -> dict:
    """Acceptance (EUPHEMIA 5.4.1 + 5.4.2, MAR = 1); price taker by default.

    For each exclusive parent k: the in-the-money children are accepted (each adds surplus >= 0;
    out-of-the-money leaf children cannot be), and k is valid iff parent surplus + accepted
    children's surplus >= 0. At most one parent is accepted: the valid one with the largest
    surplus (ties keep the earlier candidate, i.e. the lock first). No PRB modelled (ASSUMED).

    v0.19.0: with ``impact_eur_mwh_per_mw`` = k > 0 every alternative is valued at its *own*
    impacted prices (``impacted_prices``), so a large cycle pays for the spread it compresses
    and the choice can move to a smaller or different cycle.
    """
    per_alt, best = {}, (None, 0.0, [])
    for a in family.alternatives:
        pa = impacted_prices(a, prices, impact_eur_mwh_per_mw)
        sp = a.parent.surplus(pa)
        acc = [c for c in a.children if c.surplus(pa) >= -_EPS]
        val = sp + sum(c.surplus(pa) for c in acc)
        all_children = sp + sum(c.surplus(pa) for c in a.children)
        per_alt[a.name] = {"parent_surplus": sp, "value": val, "value_all_children": all_children,
                           "n_children": len(a.children), "n_children_in_money": len(acc),
                           "valid": bool(val >= -_EPS)}
        if val >= -_EPS and (best[0] is None or val > best[1] + 1e-9):
            best = (a.name, val, acc)
    name, val, acc = best
    return {"chosen": name, "accepted_surplus": float(val) if name else 0.0,
            "accepted_children": [next(iter(c.volumes)) for c in acc] if name else [],
            "n_dropped_children": (per_alt[name]["n_children"] - per_alt[name]["n_children_in_money"]) if name else 0,
            "per_alt": per_alt}


def apply_exclusive_outcome(family: ExclusiveLinksFamily, result: dict) -> dict:
    """Schedule for every hour any alternative touches: only the accepted parent and children trade."""
    out = {t: Decision(note="sim_xlinks_none") for t in family.hours}
    name = result.get("chosen")
    if name is None:
        return out
    alt = next(a for a in family.alternatives if a.name == name)
    acc = set(result["accepted_children"])
    for t in family.hours:
        c = alt.parent.volumes.get(t, 0.0)
        d = sum(ch.volumes.get(t, 0.0) for ch in alt.children if t in acc)
        out[t] = Decision(charge_mw=c, discharge_mw=d, note=f"sim_xlinks_{name}")
    return out


def candidate_price_paths(fan: pd.DataFrame, names=DEFAULT_CANDIDATES) -> dict:
    """Ex-ante price paths the candidates are optimised on (all from the gate-closure fan).

    lock = P50; early / late = P50 shifted one hour earlier / later (edge hour repeated);
    p10 / p90 = the fan tails as alternative shapes; one_cycle = P50 with a one-EFC throughput cap
    (the cap itself is applied by the caller).

    v0.22.0: early2 / late2 = two-hour shifts; p25 / p75 = midpoints of P10-P50 / P50-P90 (linear
    interpolation PROXY, the fan has no 25/75 quantiles); vol_hi / vol_lo = P50 spread around its
    daily mean scaled by 1.5 / 0.75 (a larger or smaller expected spread moves which hours clear the
    cost hurdle); two_cycle = P50 with a two-EFC cap. Unknown names raise.
    """
    p50 = fan["p50"].astype(float)
    paths = {}
    for n in names:
        if n in ("lock", "one_cycle", "two_cycle"):
            paths[n] = p50
        elif n in ("early", "early2"):
            paths[n] = p50.shift(-(2 if n == "early2" else 1)).ffill()
        elif n in ("late", "late2"):
            paths[n] = p50.shift(2 if n == "late2" else 1).bfill()
        elif n == "p10":
            paths[n] = fan["p10"].astype(float)
        elif n == "p90":
            paths[n] = fan["p90"].astype(float)
        elif n == "p25":
            paths[n] = 0.5 * (fan["p10"].astype(float) + p50)
        elif n == "p75":
            paths[n] = 0.5 * (fan["p90"].astype(float) + p50)
        elif n in ("vol_hi", "vol_lo"):
            a = VOL_SCALE_HI if n == "vol_hi" else VOL_SCALE_LO
            m = p50.mean()
            paths[n] = m + a * (p50 - m)
        else:
            raise ValueError(f"unknown candidate {n!r}; known: {KNOWN_CANDIDATES}")
    return paths


def expected_dropped_sell_hours(plan: dict, path: pd.Series, sell_floor: float = 0.0) -> list:
    """Net discharge hours of ``plan`` whose ex-ante price on ``path`` is below the sell floor (v0.25.0).

    A single-period SELL child with limit ``sell_floor`` is rejected when its realised price is below
    the floor. At gate closure the realised price is unknown, so the candidate's own ex-ante price
    path is used as the predictor: a discharge hour with path price < sell_floor is *expected* to be
    dropped. Hours missing from ``path`` are ignored.
    """
    out = []
    for t in path.index:
        if _net(plan.get(t)) < -_EPS and np.isfinite(path.loc[t]) and float(path.loc[t]) < float(sell_floor):
            out.append(t)
    return out


def simulate_executed_schedule(plan: dict, hours, battery, start_soc: float, dropped=()) -> dict:
    """Physical schedule that executes when the sell children in ``dropped`` are rejected (v0.25.0).

    Walks the delivery hours in order: a dropped discharge hour does nothing, every other planned
    action is clipped to the battery power and SoC limits exactly as the simulator does. Returns
    hour -> (charge_mw, discharge_mw) of the executed (grid-side) action. Used for diagnostics and
    tests; the candidate itself is re-optimised rather than clipped.
    """
    eta_c, eta_d = battery.eta_charge, battery.eta_discharge
    e = float(start_soc) * battery.energy_mwh
    e_min, e_max = battery.soc_min * battery.energy_mwh, battery.soc_max * battery.energy_mwh
    dropped = set(dropped)
    out = {}
    for t in hours:
        n = _net(plan.get(t))
        ch = dh = 0.0
        if n > _EPS:
            ch = min(n, battery.power_mw, max(0.0, (e_max - e) / eta_c))
            e += ch * eta_c
        elif n < -_EPS and t not in dropped:
            dh = min(-n, battery.power_mw, max(0.0, (e - e_min) * eta_d))
            e -= dh / eta_d
        out[t] = (float(ch), float(dh))
    return out

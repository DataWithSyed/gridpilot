#!/usr/bin/env python3
"""Exclusive Links: several candidate cycles per day, the exchange keeps the best one (v0.18.0).

Paper trading only — no orders, no exchange connectivity.

v0.17.0 submitted the locked P50 cycle as one linked family; the exchange could only accept or
reject it. EPEX SPOT's Exclusive Links family (exclusive BUY parents, single-period SELL
children) lets the coupling algorithm pick at most one of several candidate cycles, the valid one
with the largest surplus at the clearing prices. Candidates are all built at the 12:00 gate from
the same ex-ante fan: lock (P50), early / late (P50 shifted one hour), p10 / p90 (fan tails as
alternative shapes) and one_cycle (P50 with a one-EFC cap).

Pre-declared before the run: all six candidates, m = 1.

    python packages/simulator/scripts/run_exclusive_links_sim.py         # 5 replays, < 0.5 GB
    python packages/simulator/scripts/run_exclusive_links_sim.py --plot-only
"""
from __future__ import annotations

import gc
import json
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _srcpaths import add_src_paths  # noqa: E402

add_src_paths(ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from gridpilot_backtest.costs import SOURCED_COSTS  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_cvar_fan_sim import cvar_days  # noqa: E402
from run_fan_calibration_sim import DUMP, _daily_cash, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
V013_LAG1RES_NET = 74_295.0
V017_SPREAD_M1_NET = 74_434.0
ALL6 = ("lock", "early", "late", "p10", "p90", "one_cycle")
PRE_DECLARED = "xlinks all6|m=1"
ARMS = [("lock", "cost_aware", None, None),
        ("xlinks lock-only|m=1", "exclusive_links", 1.0, ("lock",)),
        ("xlinks shifts|m=1", "exclusive_links", 1.0, ("lock", "early", "late")),
        ("xlinks all6|m=1", "exclusive_links", 1.0, ALL6),
        ("xlinks all6|m=0", "exclusive_links", 0.0, ALL6)]


def _daily_net(s: dict, costs) -> pd.Series:
    """Daily market cash - fee - slippage - wear (the simulator's net objective), EUR/day."""
    act = s["actions"]
    gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
    px = act["price"].fillna(0.0).to_numpy()
    add = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    net = px * (gout - gin) - add * (gin + gout)
    day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date.to_numpy()
    return pd.Series(net, index=day).groupby(level=0).sum()


def _daily_throughput(s: dict) -> pd.Series:
    act = s["actions"]
    day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date.astype(str).to_numpy()
    return pd.Series((act["grid_in_mwh"] + act["grid_out_mwh"]).to_numpy(), index=day).groupby(level=0).sum()


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, daily, dnet = {}, {}, {}
    for name, pol, m, cands in ARMS:
        kw = {} if cands is None else {"xlinks_candidates": cands, "spread_margin_mult": m}
        cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                        precomputed_fans=fans, **kw)
        s = run_simulation(scen, cfg)
        d, mc, efc = _daily_cash(s, costs)
        daily[name] = d
        dnet[name] = _daily_net(s, costs)
        thr = float(s["actions"]["grid_in_mwh"].sum() + s["actions"]["grid_out_mwh"].sum())
        log = (s.get("exclusive_links") or {}).get("log") or []
        oc = Counter(e["outcome"] for e in log)
        chosen = Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted")
        n_alt = [e["n_alternatives"] for e in log if "n_alternatives" in e]
        dthr = _daily_throughput(s)
        acc_days = [e for e in log if e.get("outcome") == "accepted"]
        clip = float(sum(max(0.0, e["accepted_mwh"] - float(dthr.get(e["delivery_day"], 0.0))) for e in acc_days))
        rows[name] = {"policy": pol, "margin_mult": m, "candidates": list(cands) if cands else None,
                      "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]), "market_cash_net_fee_eur": mc,
                      "efc": efc, "throughput_mwh": thr, "daily_cvar5_eur": cvar_days(d), "worst_day_eur": float(d.min()),
                      "loss_days": int((d < 0).sum()), "days": int(len(d)),
                      "pf_oracle_net_eur": float(s["pnl"]["perfect_foresight_net_eur"]), "killed": bool(s["risk"]["killed"]),
                      "outcomes": dict(oc), "chosen": {str(k): v for k, v in chosen.items()},
                      "mean_distinct_alternatives": float(np.mean(n_alt)) if n_alt else None,
                      "days_with_dropped_children": int(sum(1 for e in acc_days if e.get("n_dropped_children", 0) > 0)),
                      "dropped_children": int(sum(e.get("n_dropped_children", 0) for e in acc_days)),
                      "accepted_minus_delivered_mwh_imbalance_proxy": clip}
        r = rows[name]
        print(f"{name:22s} net {r['net_after_wear_and_fee_eur']:9.0f} EFC {efc:6.1f} outcomes {dict(oc)} "
              f"chosen {dict(chosen)} alts {r['mean_distinct_alternatives']} clip {clip:.2f}  {time.time()-t0:.0f}s", flush=True)
        del s
        gc.collect()
    lock_thr = rows["lock"]["throughput_mwh"]
    for r in rows.values():
        r["fill_share_of_lock_throughput"] = r["throughput_mwh"] / lock_thr if lock_thr else None
    ci = {f"{n} minus lock": block_bootstrap_mean_diff_ci(daily[n], daily["lock"], block=7, n_boot=400, alpha=0.10, seed=0)
          for n in daily if n != "lock"}
    ci_net = {f"{n} minus lock": block_bootstrap_mean_diff_ci(dnet[n], dnet["lock"], block=7, n_boot=400, alpha=0.10, seed=0)
              for n in dnet if n != "lock"}
    ci_net["xlinks all6|m=1 minus xlinks lock-only|m=1"] = block_bootstrap_mean_diff_ci(
        dnet["xlinks all6|m=1"], dnet["xlinks lock-only|m=1"], block=7, n_boot=400, alpha=0.10, seed=0)
    for n in rows:
        rows[n]["net_loss_days"] = int((dnet[n] < -1e-9).sum())
        rows[n]["worst_net_day_eur"] = float(dnet[n].min())
        rows[n]["days_differing_from_lock"] = int(((dnet[n] - dnet["lock"]).abs() > 1e-6).sum())
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published", "fundamentals_vintage": "lag1-res",
           "forecast": "precomputed ML lag1-res fans (v0.13.0 dump)",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "exclusive_links": {
               "product": "one EPEX Exclusive Links family per delivery day: exclusive BUY parent per candidate cycle (charge hours), one single-period SELL child per discharge hour; at most one parent accepted",
               "rules": "EUPHEMIA public description (18 Dec 2025) s.5.4, 5.4.1, 5.4.2; EPEX SPOT Operational Rules 16 Apr 2025 Title 1 s.3 Exclusive Links + SDAC parameters (3 families / portfolio + area, 24 exclusive blocks / family, 25 children / parent, 1 period / child, 200 children); EPEX press release 12 Sep 2024",
               "candidates": "lock = P50 LP; early / late = P50 shifted -1 / +1 h; p10 / p90 = LP on the fan tails; one_cycle = P50 LP with throughput <= 2 x E",
               "pre_declared": PRE_DECLARED, "sell_floor_eur_mwh": 0.0,
               "price_taker": "ASSUMED: a 1 MW family does not move the SDAC clearing price",
               "no_paradoxical_rejection": "ASSUMED: valid in-the-money families are not rejected",
               "resolution": "hourly blocks vs the hourly mean of 15-min DA prices",
               "acceptance_known": "at DA publication (~12:57 D-1); not lookahead (the exchange uses the same prices)",
               "imbalance_proxy": "accepted block MWh minus delivered MWh on accepted days (physical clipping after a dropped child)"},
           "v013_lag1res_net_eur": V013_LAG1RES_NET, "v017_spread_m1_net_eur": V017_SPREAD_M1_NET, "arms": rows,
           "daily_cash_ci": ci, "daily_net_ci": ci_net,
           "ci_note": "daily_cash = market cash - fee; daily_net also subtracts the ASSUMED wear (the objective the margin targets); 7-day moving-block bootstrap, 400 draws, 90 %, seed 0",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    pd.DataFrame(daily).to_csv(OUT / "exclusive_links_sim_daily_cash.csv", float_format="%.2f")
    pd.DataFrame(dnet).to_csv(OUT / "exclusive_links_sim_daily_net.csv", float_format="%.2f")
    (OUT / "exclusive_links_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    plot(rows, ci_net)
    print(json.dumps({"daily_cash_ci": ci, "daily_net_ci": ci_net}, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(rows: dict, ci: dict) -> None:
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.2))
    names = list(rows)
    ax[0].barh(range(len(names)), [rows[n]["net_after_wear_and_fee_eur"] / 1e3 for n in names], color="#4C78A8")
    ax[0].set_yticks(range(len(names)), names, fontsize=7)
    lo = min(rows[n]["net_after_wear_and_fee_eur"] for n in names) / 1e3
    ax[0].set_xlim(lo - 2, max(rows[n]["net_after_wear_and_fee_eur"] for n in names) / 1e3 + 1)
    ax[0].set_xlabel("Net after wear + fee (k€), 2025-11-01 → 2026-10-30")
    ax[0].set_title("Exclusive Links arms vs the lock (paper)", fontsize=9)
    ax[0].grid(alpha=0.3, axis="x")
    keys = [k for k in ci]
    m = [ci[k]["mean_diff"] for k in keys]
    lo_ = [ci[k]["ci_low"] for k in keys]
    hi = [ci[k]["ci_high"] for k in keys]
    y = np.arange(len(keys))
    ax[1].errorbar(m, y, xerr=[np.subtract(m, lo_), np.subtract(hi, m)], fmt="o", capsize=3)
    ax[1].axvline(0, color="k", lw=0.8)
    ax[1].set_yticks(y, [k.replace(" minus ", "\n - ") for k in keys], fontsize=6)
    ax[1].set_xlabel("Δ net €/day (90 % block-bootstrap CI)")
    ax[1].set_title("Daily net differences", fontsize=9)
    ax[1].grid(alpha=0.3)
    fig.suptitle("GridPilot v0.18.0 - Exclusive Links candidate cycles (paper trading only, no orders)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "exclusive_links_sim.png", dpi=130)


if __name__ == "__main__":
    if "--plot-only" in sys.argv:
        r = json.loads((OUT / "exclusive_links_sim.json").read_text())
        plot(r["arms"], r["daily_net_ci"])
        raise SystemExit(0)
    raise SystemExit(main())

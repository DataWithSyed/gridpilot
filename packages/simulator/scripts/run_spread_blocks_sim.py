#!/usr/bin/env python3
"""Spread-aware placement: the locked P50 schedule as one SDAC linked block family (v0.17.0).

Paper trading only — no orders, no exchange connectivity.

Plan item 1 remainder ("spread-aware (block / linked orders on the charge-discharge price
difference)"). v0.16.0 showed that per-hour limits break charge/discharge pairs. This experiment
submits the locked P50 cycle as a fill-or-kill linked family (parent BUY on the charge hours,
child SELL on the discharge hours). The whole cycle executes iff its market cash at the realised
DA prices covers ``margin_mult`` x (fee + slip + wear) x throughput and the discharge VWAP is
at least ``sell_floor`` (0 EUR/MWh). Days with only one side keep the price-taking lock.

    python packages/simulator/scripts/run_spread_blocks_sim.py         # 6 replays, ~5 min, < 0.4 GB
    python packages/simulator/scripts/run_spread_blocks_sim.py --plot-only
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
PRE_DECLARED = "spread|m=1"
ARMS = [("cost_aware", None), ("spread_blocks", 0.0), ("spread_blocks", 0.5),
        ("spread_blocks", 1.0), ("spread_blocks", 2.0), ("spread_blocks", 5.0)]


def _daily_net(s: dict, costs) -> pd.Series:
    """Daily market cash - fee - slippage - wear (the simulator's net objective), EUR/day."""
    act = s["actions"]
    gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
    px = act["price"].fillna(0.0).to_numpy()
    add = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    net = px * (gout - gin) - add * (gin + gout)
    day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date.to_numpy()
    return pd.Series(net, index=day).groupby(level=0).sum()


def _name(pol, m) -> str:
    return "lock" if pol == "cost_aware" else f"spread|m={m:g}"


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, daily, dnet, logs = {}, {}, {}, {}
    for pol, m in ARMS:
        name = _name(pol, m)
        cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                        precomputed_fans=fans, spread_margin_mult=0.0 if m is None else m)
        s = run_simulation(scen, cfg)
        d, mc, efc = _daily_cash(s, costs)
        daily[name] = d
        dnet[name] = _daily_net(s, costs)
        thr = float(s["actions"]["grid_in_mwh"].sum() + s["actions"]["grid_out_mwh"].sum())
        log = (s.get("spread_blocks") or {}).get("log") or []
        logs[name] = log
        oc = Counter(e["outcome"] for e in log)
        rows[name] = {"policy": pol, "margin_mult": m,
                      "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]), "market_cash_net_fee_eur": mc,
                      "efc": efc, "throughput_mwh": thr, "daily_cvar5_eur": cvar_days(d), "worst_day_eur": float(d.min()),
                      "loss_days": int((d < 0).sum()), "days": int(len(d)),
                      "pf_oracle_net_eur": float(s["pnl"]["perfect_foresight_net_eur"]), "killed": bool(s["risk"]["killed"]),
                      "outcomes": dict(oc), "n_families": sum(oc[k] for k in oc if k.startswith(("both", "parent", "none"))),
                      "n_both": oc.get("both", 0), "n_parent_only": oc.get("parent_only", 0), "n_none": oc.get("none", 0),
                      "n_fallback": oc.get("lock_fallback_one_sided", 0) + oc.get("lock_fallback_price_gap", 0)}
        r = rows[name]
        print(f"{name:16s} net {r['net_after_wear_and_fee_eur']:9.0f} EFC {efc:6.1f} thr {thr:7.0f} "
              f"both {r['n_both']} parent {r['n_parent_only']} none {r['n_none']} fallback {r['n_fallback']} "
              f"CVaR5 {r['daily_cvar5_eur']:7.1f} loss {r['loss_days']}  {time.time()-t0:.0f}s", flush=True)
        del s
        gc.collect()
    lock_thr = rows["lock"]["throughput_mwh"]
    for r in rows.values():
        r["fill_share_of_lock_throughput"] = r["throughput_mwh"] / lock_thr if lock_thr else None
    ci = {f"{n} minus lock": block_bootstrap_mean_diff_ci(daily[n], daily["lock"], block=7, n_boot=400, alpha=0.10, seed=0)
          for n in daily if n != "lock"}
    ci_net = {f"{n} minus lock": block_bootstrap_mean_diff_ci(dnet[n], dnet["lock"], block=7, n_boot=400, alpha=0.10, seed=0)
              for n in dnet if n != "lock"}
    for n in rows:
        rows[n]["net_loss_days"] = int((dnet[n] < -1e-9).sum())
        rows[n]["worst_net_day_eur"] = float(dnet[n].min())
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published", "fundamentals_vintage": "lag1-res",
           "forecast": "precomputed ML lag1-res fans (v0.13.0 dump)",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "spread_blocks": {
               "product": "one linked fill-or-kill family per delivery day: parent BUY on charge hours, child SELL on discharge hours",
               "rules": "EUPHEMIA public description s.5.4 / 5.4.1 (NEMO Committee); EPEX Operational Rules 16 Apr 2025 Title 1; Block parameters 13 Dec 2023 (DE-LU: 10 families / SAB, 7 blocks / family)",
               "price_limits": "SDAC HMMCP (ACER Decision 02/2026 Annex I; NEMO Committee 7 May 2026): +4000; min -500 until delivery 28 May 2026, -600 from 29 May 2026",
               "pre_declared": PRE_DECLARED, "margin_grid": [0, 0.5, 1, 2, 5], "sell_floor_eur_mwh": 0.0,
               "price_taker": "ASSUMED: a 1 MW family does not move the SDAC clearing price",
               "no_paradoxical_rejection": "ASSUMED: in-the-money families are not rejected",
               "resolution": "hourly blocks vs the hourly mean of 15-min DA prices",
               "acceptance_known": "at DA publication (~12:57 D-1); not lookahead (the exchange uses the same prices)"},
           "v013_lag1res_net_eur": V013_LAG1RES_NET, "arms": rows, "daily_cash_ci": ci,
           "daily_net_ci": ci_net, "ci_note": "daily_cash = market cash - fee (as in v0.14-0.16); daily_net also subtracts the ASSUMED wear, the objective the margin targets",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    pd.DataFrame(daily).to_csv(OUT / "spread_blocks_sim_daily_cash.csv", float_format="%.2f")
    pd.DataFrame(dnet).to_csv(OUT / "spread_blocks_sim_daily_net.csv", float_format="%.2f")
    (OUT / "spread_blocks_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    plot(rows, ci_net)
    print(json.dumps({"daily_cash_ci": ci, "daily_net_ci": ci_net, "outcomes": {n: rows[n]["outcomes"] for n in rows}}, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(rows: dict, ci: dict) -> None:
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    names = [n for n in rows if n != "lock"]
    xs = [rows[n]["fill_share_of_lock_throughput"] for n in names]
    ax[0].plot(xs, [rows[n]["net_after_wear_and_fee_eur"] / 1e3 for n in names], marker="o", label="linked family")
    for n, x in zip(names, xs):
        ax[0].annotate(n.split("|")[1], (x, rows[n]["net_after_wear_and_fee_eur"] / 1e3), fontsize=7)
    ax[0].scatter([1.0], [rows["lock"]["net_after_wear_and_fee_eur"] / 1e3], marker="*", s=120, color="k",
                  label="cost-aware P50 lock", zorder=5)
    ax[0].set_xlabel("Throughput / lock throughput (fill share)")
    ax[0].set_ylabel("Net after wear + fee (k€)")
    ax[0].set_title("Linked-block cycle vs fill, 2025-11-01 → 2026-10-30 (paper)", fontsize=9)
    ax[0].legend(fontsize=7); ax[0].grid(alpha=0.3)
    m = [ci[f"{n} minus lock"]["mean_diff"] for n in names]
    lo = [ci[f"{n} minus lock"]["ci_low"] for n in names]
    hi = [ci[f"{n} minus lock"]["ci_high"] for n in names]
    y = np.arange(len(names))
    ax[1].errorbar(m, y, xerr=[np.subtract(m, lo), np.subtract(hi, m)], fmt="o", capsize=3)
    ax[1].axvline(0, color="k", lw=0.8)
    ax[1].set_yticks(y, names, fontsize=7)
    ax[1].set_xlabel("Δ €/day vs lock (90 % block-bootstrap CI)")
    ax[1].set_title("Mean daily net (after fee + ASSUMED wear) vs the lock", fontsize=9)
    ax[1].grid(alpha=0.3)
    fig.suptitle("GridPilot v0.17.0 - spread-aware linked blocks (paper trading only, no orders)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "spread_blocks_sim.png", dpi=130)


if __name__ == "__main__":
    if "--plot-only" in sys.argv:
        r = json.loads((OUT / "spread_blocks_sim.json").read_text())
        plot(r["arms"], r["daily_net_ci"])
        raise SystemExit(0)
    raise SystemExit(main())

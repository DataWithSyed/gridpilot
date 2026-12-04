#!/usr/bin/env python3
"""Fill-learned shading of schedule-anchored bids on the strictly ex-ante ML fan (v0.16.0; paper only, no orders).

Plan item 1 remainder ("bid placement learned from realised fills, causal only"). The cost-aware lock
commits the P50 LP schedule at any clearing price. ``policy="anchored_bids"`` bids the same volumes
with a fan-scaled limit (charge <= P50 + k (P90 - P50), discharge >= P50 - k (P50 - P10)); k = inf is
the lock. ``anchored_shade="learned"`` (pre-declared arm) picks k each gate closure from
{0, 0.25, 0.5, 1, 2, 4, inf} by replaying the last 60 public delivery days with their own fan, plan
and realised start SoC (``gridpilot_forecast.fill_learning.FillLearner``).

Arms (all replay the stored v0.13.0 lag1-res ML fans, ``forecast="precomputed"``):
    cost_aware lock (reference, must reproduce 74,295 EUR)
    anchored k = inf (must equal the lock), k = 0, 0.5, 1, 2, 4, learned (pre-declared)

    python packages/simulator/scripts/run_anchored_bids_sim.py      # 8 replays, ~5.5 min, < 0.4 GB
    python packages/simulator/scripts/run_anchored_bids_sim.py --plot-only
"""
from __future__ import annotations

import gc
import json
import math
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
PRE_DECLARED = "learned"
ARMS = [("cost_aware", None), ("anchored_bids", math.inf), ("anchored_bids", 0.0), ("anchored_bids", 0.5),
        ("anchored_bids", 1.0), ("anchored_bids", 2.0), ("anchored_bids", 4.0), ("anchored_bids", "learned")]


def _name(pol, k) -> str:
    if pol == "cost_aware":
        return "lock"
    return f"anchored|{k}" if isinstance(k, str) else f"anchored|k={'inf' if math.isinf(k) else f'{k:g}'}"


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, daily, learned_k = {}, {}, None
    for pol, k in ARMS:
        name = _name(pol, k)
        cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                        precomputed_fans=fans, anchored_shade=k if k is not None else "learned")
        s = run_simulation(scen, cfg)
        d, mc, efc = _daily_cash(s, costs)
        daily[name] = d
        thr = float(s["actions"]["grid_in_mwh"].sum() + s["actions"]["grid_out_mwh"].sum())
        rows[name] = {"policy": pol, "shade": (None if k is None else ("inf" if (not isinstance(k, str) and math.isinf(k)) else k)),
                      "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]), "market_cash_net_fee_eur": mc,
                      "efc": efc, "throughput_mwh": thr, "daily_cvar5_eur": cvar_days(d), "worst_day_eur": float(d.min()),
                      "loss_days": int((d < 0).sum()), "days": int(len(d)),
                      "pf_oracle_net_eur": float(s["pnl"]["perfect_foresight_net_eur"]), "killed": bool(s["risk"]["killed"])}
        if k == "learned":
            log = s.get("anchored_learner_log", [])
            ks = Counter("inf" if e["k"] is None else f"{e['k']:g}" for e in log)
            learned_k = {"chosen_k_counts": dict(ks), "fallback_days": sum(1 for e in log if e["source"] != "learned"),
                         "log": log}
        r = rows[name]
        print(f"{name:20s} net {r['net_after_wear_and_fee_eur']:9.0f} EFC {efc:6.1f} thr {thr:7.0f} CVaR5/day "
              f"{r['daily_cvar5_eur']:7.1f} loss days {r['loss_days']}  {time.time() - t0:.0f}s", flush=True)
        del s
        gc.collect()
    lock_thr = rows["lock"]["throughput_mwh"]
    for r in rows.values():
        r["fill_share_of_lock_throughput"] = r["throughput_mwh"] / lock_thr if lock_thr else None
    ci = {f"{n} minus lock": block_bootstrap_mean_diff_ci(daily[n], daily["lock"], block=7, n_boot=400, alpha=0.10, seed=0)
          for n in daily if n != "lock"}
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published", "fundamentals_vintage": "lag1-res",
           "forecast": "precomputed ML lag1-res fans (v0.13.0 dump)",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "anchored": {"limits": "charge <= P50 + k (P90 - P50); discharge >= P50 - k (P50 - P10); k = inf = lock",
                        "pre_declared": PRE_DECLARED, "grid": [0, 0.25, 0.5, 1, 2, 4, "inf"], "lookback_days": 60,
                        "min_days": 10, "price_taker": "ASSUMED: a 1 MW bid does not move the SDAC clearing price",
                        "terminal_energy_value": "ASSUMED eta_discharge x median realised price of the replayed day"},
           "v013_lag1res_net_eur": V013_LAG1RES_NET, "arms": rows, "daily_cash_ci": ci, "learned": learned_k,
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    pd.DataFrame(daily).to_csv(OUT / "anchored_bids_sim_daily_cash.csv", float_format="%.2f")
    (OUT / "anchored_bids_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    plot(rows, ci)
    print(json.dumps({"daily_cash_ci": ci, "learned_k": learned_k["chosen_k_counts"] if learned_k else None}, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(rows: dict, ci: dict) -> None:
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    ks = sorted((n for n in rows if n.startswith("anchored|k=")), key=lambda n: rows[n]["fill_share_of_lock_throughput"])
    xs = [rows[n]["fill_share_of_lock_throughput"] for n in ks]
    ax[0].plot(xs, [rows[n]["net_after_wear_and_fee_eur"] / 1e3 for n in ks], marker="o", label="fixed shade k")
    for n, x in zip(ks, xs):
        ax[0].annotate(n.split("|")[1], (x, rows[n]["net_after_wear_and_fee_eur"] / 1e3), fontsize=7)
    L = rows["anchored|learned"]
    ax[0].scatter([L["fill_share_of_lock_throughput"]], [L["net_after_wear_and_fee_eur"] / 1e3], marker="D", color="C3",
                  label="learned k (pre-declared)", zorder=4)
    ax[0].scatter([1.0], [rows["lock"]["net_after_wear_and_fee_eur"] / 1e3], marker="*", s=120, color="k",
                  label="cost-aware P50 lock", zorder=5)
    ax[0].set_xlabel("Throughput / lock throughput (fill share)")
    ax[0].set_ylabel("Net after wear + fee (k€)")
    ax[0].set_title("Limit shading vs fill, 2025-11-01 → 2026-10-30 (paper)", fontsize=9)
    ax[0].legend(fontsize=7); ax[0].grid(alpha=0.3)
    names = [n for n in rows if n != "lock"]
    m = [ci[f"{n} minus lock"]["mean_diff"] for n in names]
    lo = [ci[f"{n} minus lock"]["ci_low"] for n in names]
    hi = [ci[f"{n} minus lock"]["ci_high"] for n in names]
    y = np.arange(len(names))
    ax[1].errorbar(m, y, xerr=[np.subtract(m, lo), np.subtract(hi, m)], fmt="o", capsize=3)
    ax[1].axvline(0, color="k", lw=0.8)
    ax[1].set_yticks(y, names, fontsize=7)
    ax[1].set_xlabel("Δ €/day vs lock (90 % block-bootstrap CI)")
    ax[1].set_title("Mean daily cash vs the cost-aware lock", fontsize=9)
    ax[1].grid(alpha=0.3)
    fig.suptitle("GridPilot v0.16.0 - fill-learned bid shading (paper trading only, no orders)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "anchored_bids_sim.png", dpi=130)


if __name__ == "__main__":
    if "--plot-only" in sys.argv:  # redraw from the stored JSON without re-running the replays
        r = json.loads((OUT / "anchored_bids_sim.json").read_text())
        plot(r["arms"], r["daily_cash_ci"])
        raise SystemExit(0)
    raise SystemExit(main())

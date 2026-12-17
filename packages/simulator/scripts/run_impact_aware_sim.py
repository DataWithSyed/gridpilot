#!/usr/bin/env python3
"""Impact-aware planning: the fair baseline for the price-impact stress test (v0.20.0).

Paper trading only: no orders, no exchange connectivity.

v0.19.0 charged the lock k q^2 for its own price impact but still *planned* it as a price taker, so
the lock was a straw man next to Exclusive Links (whose clearing already saw the impact). Here the
cost-aware LP maximises sum p q - k q^2 (piecewise-linear, 8 segments per direction and hour) for the
lock and for every Exclusive Links candidate. Same harness, fans, fees, wear and PROXY slope as v0.19.0.

Pre-declared before the run (fleet N = 1,000 MW, central slope):
  (a) lock impact-aware minus lock taker-planned   (does planning for impact pay?)
  (b) xlinks impact-aware minus lock impact-aware  (does the Exclusive Links edge survive a fair baseline?)

    python packages/simulator/scripts/run_impact_aware_sim.py     # 14 replays, ~10-15 min, < 0.5 GB
    python packages/simulator/scripts/run_impact_aware_sim.py --plot-only
"""
from __future__ import annotations

import gc
import json
import sys
import time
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
from gridpilot_forecast.price_impact import impact_cost, per_unit_impact  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402
from run_price_impact_sim import ALL6, _daily, slope_proxy  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
FLEETS_MW = (0, 250, 1000, 2000)
PRE_DECLARED = {"fleet_mw": 1000, "a": "lock|aware minus lock|taker", "b": "xlinks|aware minus lock|aware"}
V019 = {"lock|taker": {0: 74_295.0, 1000: 68_009.0, 2000: 61_724.0}, "xlinks|taker": {0: 78_065.0, 1000: 72_163.0, 2000: 66_790.0}}


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    sl = slope_proxy()
    slope = sl["slope_eur_mwh_per_mw"]
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, dnet = [], {}
    for n in FLEETS_MW:
        k = per_unit_impact(slope, n)
        for arm, pol, kw in (("lock", "cost_aware", {}),
                             ("xlinks", "exclusive_links", {"xlinks_candidates": ALL6, "spread_margin_mult": 1.0})):
            for plan in (("taker",) if n == 0 else ("taker", "aware")):
                cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                                precomputed_fans=fans, price_impact_eur_mwh_per_mw=k,
                                impact_aware_planning=(plan == "aware"), **kw)
                s = run_simulation(scen, cfg)
                act = s["actions"]
                thr = float(act["grid_in_mwh"].sum() + act["grid_out_mwh"].sum())
                q = (act["grid_in_mwh"] - act["grid_out_mwh"]).abs()
                dn = _daily(s, costs)
                key = f"{arm}|{plan}"
                dnet[(key, n)] = dn
                r = {"arm": key, "fleet_mw": n, "k_eur_mwh_per_mw": k, "net_eur": float(s["pnl"]["ml_net_eur"]),
                     "throughput_mwh": thr, "efc": thr / 4.0, "own_impact_cost_eur": impact_cost(act["grid_in_mwh"], act["grid_out_mwh"], k),
                     "mean_abs_position_mw_when_active": float(q[q > 1e-6].mean()) if (q > 1e-6).any() else 0.0,
                     "active_hours": int((q > 1e-6).sum()), "net_loss_days": int((dn < -1e-9).sum())}
                rows.append(r)
                print(f"N={n:5d} k={k:7.4f} {key:14s} net {r['net_eur']:9.0f} thr {thr:7.0f} impact {r['own_impact_cost_eur']:8.0f} "
                      f"|q| {r['mean_abs_position_mw_when_active']:.3f} hours {r['active_hours']}  {time.time()-t0:.0f}s", flush=True)
                del s
                gc.collect()
    for n in FLEETS_MW:
        if n == 0:
            continue
        for arm in ("lock", "xlinks"):
            dnet[(f"{arm}|aware", 0)] = dnet[(f"{arm}|taker", 0)]
    cis = {}
    for n in FLEETS_MW:
        cis[str(n)] = {
            "a_lock_aware_minus_lock_taker": block_bootstrap_mean_diff_ci(dnet[("lock|aware", n)], dnet[("lock|taker", n)], block=7, n_boot=400, alpha=0.10, seed=0),
            "b_xlinks_aware_minus_lock_aware": block_bootstrap_mean_diff_ci(dnet[("xlinks|aware", n)], dnet[("lock|aware", n)], block=7, n_boot=400, alpha=0.10, seed=0),
            "xlinks_aware_minus_xlinks_taker": block_bootstrap_mean_diff_ci(dnet[("xlinks|aware", n)], dnet[("xlinks|taker", n)], block=7, n_boot=400, alpha=0.10, seed=0),
        }
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published", "forecast": "precomputed ML lag1-res fans (v0.13.0 dump)",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "slope_proxy": sl, "pre_declared": PRE_DECLARED, "impact_segments": 8,
           "planning": "aware = cost-aware LP maximises sum p q - k q^2 (PWL, 8 segments) on the P50 path and on every xlinks candidate path; "
                       "taker = v0.19.0 planning (price taker); settlement identical (every tick at p + k q; xlinks cleared on impacted prices)",
           "v019_reference_net_eur": V019, "arms": rows, "daily_net_ci": cis,
           "ci_note": "daily net = cash at impacted prices - fee - ASSUMED wear; 7-day moving-block bootstrap, 400 draws, 90 %, seed 0",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "impact_aware_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    pd.DataFrame({f"{a}|N={n}": v for (a, n), v in dnet.items()}).to_csv(OUT / "impact_aware_sim_daily_net.csv", float_format="%.2f")
    plot(res)
    print(pd.DataFrame(rows).round(3).to_string())
    print(json.dumps(cis, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    df = pd.DataFrame(res["arms"])
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.3))
    sty = {"lock|taker": ("#4C78A8", "--"), "lock|aware": ("#4C78A8", "-"), "xlinks|taker": ("#E45756", "--"), "xlinks|aware": ("#E45756", "-")}
    for arm, (col, ls) in sty.items():
        s = df[(df.arm == arm) | ((df.fleet_mw == 0) & (df.arm == arm.replace("aware", "taker")))].sort_values("fleet_mw")
        ax[0].plot(s.fleet_mw, s.net_eur / 1e3, marker="o", color=col, ls=ls, label=arm)
    ax[0].set_xlabel("Fleet bidding as one portfolio (MW)")
    ax[0].set_ylabel("Net per 1 MW unit after fee + wear (k EUR/yr)")
    ax[0].set_title("Taker-planned (dashed) vs impact-aware (solid)", fontsize=9)
    ax[0].legend(fontsize=7)
    ax[0].grid(alpha=0.3)
    ci = res["daily_net_ci"]
    ns = [x for x in ci if x != "0"]
    for j, (key, col, lab) in enumerate((("a_lock_aware_minus_lock_taker", "#4C78A8", "(a) lock aware - lock taker"),
                                         ("b_xlinks_aware_minus_lock_aware", "#E45756", "(b) xlinks aware - lock aware"))):
        m = np.array([ci[x][key]["mean_diff"] for x in ns])
        lo = np.array([ci[x][key]["ci_low"] for x in ns])
        hi = np.array([ci[x][key]["ci_high"] for x in ns])
        xs = np.arange(len(ns)) + (j - 0.5) * 0.2
        ax[1].errorbar(xs, m, yerr=[m - lo, hi - m], fmt="o", capsize=3, color=col, label=lab)
    ax[1].axhline(0, color="k", lw=0.8)
    ax[1].set_xticks(range(len(ns)), ns)
    ax[1].set_xlabel("Fleet MW")
    ax[1].set_ylabel("EUR/day (90 % block-bootstrap CI)")
    ax[1].legend(fontsize=7)
    ax[1].grid(alpha=0.3)
    fig.suptitle("GridPilot v0.20.0 - impact-aware planning (paper trading only; slope = PROXY)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "impact_aware_sim.png", dpi=130)


if __name__ == "__main__":
    if "--plot-only" in sys.argv:
        plot(json.loads((OUT / "impact_aware_sim.json").read_text()))
        raise SystemExit(0)
    raise SystemExit(main())

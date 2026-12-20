#!/usr/bin/env python3
"""Causal candidate pruning for Exclusive Links: same six slots, better candidates? (v0.23.0)

Paper trading only: no orders, no exchange connectivity.

v0.22.0: ext13 (up to 13 candidates) beat the hand-picked all6 by +1.89 EUR/day. If a desk caps the
family at six exclusive blocks, can it recover that gain by choosing the six causally? adapt6 = lock +
the 5 ext13 candidates with the highest trailing 28-day mean counterfactual clearing value (shadow
clearing of the full ext13 pool after each day's DA publication; warm-up 7 days uses pool order).

Pre-declared before the run:
  PRIMARY   N = 0 (price taker): adapt6 minus all6, daily net EUR, 7-day block bootstrap 95 % CI
  POST-HOC (added after the first run showed adapt6 filled slots with duplicates of the lock, mean
            3.2 distinct alternatives): adapt6_distinct = same rule but duplicates score 0. Not a headline.
  secondary N = 0: adapt6 minus ext13 (cost of the slot cap); N = 1,000 MW impact-aware
            (linear slope PROXY, v0.20.0): adapt6 minus all6.

    python packages/simulator/scripts/run_xlinks_pruning_sim.py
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
import pandas as pd  # noqa: E402

from gridpilot_backtest.costs import SOURCED_COSTS  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_forecast.exclusive_links import resolve_candidates  # noqa: E402
from gridpilot_forecast.price_impact import per_unit_impact  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402
from run_price_impact_sim import _daily, slope_proxy  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
TOP_M, WINDOW, MIN_DAYS = 6, 28, 7
PRE_DECLARED = {"primary": "N=0: adapt6 minus all6",
                "secondary": ["N=0: adapt6 minus ext13", "N=1000 impact-aware: adapt6 minus all6"],
                "rule": f"lock + top {TOP_M - 1} of ext13 by trailing {WINDOW}-day mean counterfactual value, warm-up {MIN_DAYS} days"}
ARMS = {0: ["lock", "all6", "ext13", "adapt6", "adapt6_distinct"], 1000: ["all6", "adapt6"]}


def _ci(a, b):
    return block_bootstrap_mean_diff_ci(a, b, block=7, n_boot=1000, alpha=0.05, seed=0)


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    sl = slope_proxy()
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, dnet, sel_counts = [], {}, {}
    for n, arms in ARMS.items():
        k = per_unit_impact(sl["slope_eur_mwh_per_mw"], n)
        for arm in arms:
            if arm == "lock":
                kw = {}
            elif arm.startswith("adapt6"):
                kw = {"xlinks_candidates": resolve_candidates("ext13"), "spread_margin_mult": 1.0,
                      "xlinks_prune_top_m": TOP_M, "xlinks_prune_window": WINDOW, "xlinks_prune_min_days": MIN_DAYS,
                      "xlinks_prune_dup_value": "zero" if arm == "adapt6_distinct" else "inherit"}
            else:
                kw = {"xlinks_candidates": resolve_candidates(arm), "spread_margin_mult": 1.0}
            cfg = SimConfig(costs=costs, policy="cost_aware" if arm == "lock" else "exclusive_links", project_soc=True,
                            forecast="precomputed", info_set="published", precomputed_fans=fans,
                            price_impact_eur_mwh_per_mw=k, impact_aware_planning=(n > 0), **kw)
            s = run_simulation(scen, cfg)
            act = s["actions"]
            thr = float(act["grid_in_mwh"].sum() + act["grid_out_mwh"].sum())
            xl = s.get("exclusive_links") or {}
            log = xl.get("log") or []
            chosen = Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted")
            nalt = [e.get("n_alternatives") for e in log if e.get("n_alternatives") is not None]
            if xl.get("prune"):
                plog = xl["prune"]["log"]
                sel_counts[f"{arm}|{n}"] = dict(Counter(c for e in plog for c in e["selected"]).most_common())
            dn = _daily(s, costs)
            dnet[(arm, n)] = dn
            r = {"arm": arm, "fleet_mw": n, "k": k, "net_eur": float(s["pnl"]["ml_net_eur"]),
                 "net_eur_per_day": float(dn.mean()), "throughput_mwh": thr, "net_loss_days": int((dn < -1e-9).sum()),
                 "chosen": dict(chosen.most_common()),
                 "mean_submitted_alternatives": (sum(nalt) / len(nalt)) if nalt else None,
                 "max_submitted_alternatives": max(nalt) if nalt else None}
            rows.append(r)
            print(f"N={n:5d} {arm:7s} net {r['net_eur']:9.0f} alts {r['mean_submitted_alternatives']} {time.time()-t0:.0f}s", flush=True)
            del s
            gc.collect()
    cis = {"0": {"PRIMARY_adapt6_minus_all6": _ci(dnet[("adapt6", 0)], dnet[("all6", 0)]),
                 "adapt6_minus_ext13": _ci(dnet[("adapt6", 0)], dnet[("ext13", 0)]),
                 "adapt6_minus_lock": _ci(dnet[("adapt6", 0)], dnet[("lock", 0)]),
                 "ext13_minus_all6": _ci(dnet[("ext13", 0)], dnet[("all6", 0)]),
                 "POSTHOC_adapt6_distinct_minus_all6": _ci(dnet[("adapt6_distinct", 0)], dnet[("all6", 0)]),
                 "POSTHOC_adapt6_distinct_minus_ext13": _ci(dnet[("adapt6_distinct", 0)], dnet[("ext13", 0)])},
           "1000": {"adapt6_minus_all6": _ci(dnet[("adapt6", 1000)], dnet[("all6", 1000)])}}
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "pre_declared": PRE_DECLARED,
           "slope_proxy": sl, "arms": rows, "ci_eur_per_day": cis, "adapt6_selection_counts": sel_counts,
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "xlinks_pruning_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    pd.DataFrame({f"{a}|N={n}": v for (a, n), v in dnet.items()}).to_csv(OUT / "xlinks_pruning_sim_daily_net.csv", float_format="%.2f")
    plot(res)
    print(json.dumps(cis, indent=1))
    print(json.dumps(sel_counts))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    df = pd.DataFrame(res["arms"])
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.3))
    lab = [f"{a}\n{n} MW" for a, n in zip(df.arm, df.fleet_mw)]
    ax[0].bar(range(len(df)), df.net_eur / 1e3, color=["#4C78A8" if a == "lock" else "#E45756" if a == "adapt6" else "#BAB0AC" for a in df.arm])
    ax[0].set_xticks(range(len(df)), lab, fontsize=7)
    ax[0].set_ylabel("Net per 1 MW unit after fee + wear (k EUR/yr)")
    ax[0].set_ylim(df.net_eur.min() / 1e3 * 0.9, df.net_eur.max() / 1e3 * 1.03)
    ax[0].grid(axis="y", alpha=0.3)
    sc = pd.Series(res["adapt6_selection_counts"].get("adapt6|0", {})).sort_values()
    ax[1].barh(sc.index, sc.values, color="#E45756")
    ax[1].set_xlabel("Days selected into the six slots (adapt6, N = 0)")
    ax[1].grid(axis="x", alpha=0.3)
    fig.suptitle("GridPilot v0.23.0 - causal Exclusive Links candidate pruning (paper trading only)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "xlinks_pruning_sim.png", dpi=130)


if __name__ == "__main__":
    raise SystemExit(main())

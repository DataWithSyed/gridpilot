#!/usr/bin/env python3
"""Expanded Exclusive Links candidate generators: does a larger candidate set pay? (v0.22.0)

Paper trading only: no orders, no exchange connectivity.

v0.18.0 submitted six candidate cycles (all6) per delivery day as one EPEX Exclusive Links family.
v0.22.0 adds seven generators built from the same gate-closure fan: two-hour shifts (early2, late2),
interpolated fan quantiles (p25, p75; linear-interpolation PROXY), volatility-scaled P50 (vol_hi x1.5,
vol_lo x0.75 around the daily mean) and a two-EFC capped cycle (two_cycle). ext13 = all 13
(<= 24 exclusive blocks per family; identical schedules submitted once).

Pre-declared before the run:
  PRIMARY   N = 0 (price taker): ext13 minus all6, daily net EUR, 7-day block bootstrap 95 % CI
  secondary N = 0: ext13 minus lock; N = 1,000 MW impact-aware (linear slope PROXY, v0.20.0):
            ext13 minus all6 and ext13 minus lock. Attribution arms shift / quantile / vol at N = 0.

    python packages/simulator/scripts/run_xlinks_candidates_sim.py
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
PRE_DECLARED = {"primary": "N=0: ext13 minus all6", "secondary": ["N=0: ext13 minus lock",
                "N=1000 impact-aware: ext13 minus all6", "N=1000 impact-aware: ext13 minus lock"]}
ARMS = {0: ("lock", "all6", "ext13", "shift", "quantile", "vol"), 1000: ("lock", "all6", "ext13")}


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
    rows, dnet = [], {}
    for n, arms in ARMS.items():
        k = per_unit_impact(sl["slope_eur_mwh_per_mw"], n)
        for arm in arms:
            kw = {} if arm == "lock" else {"xlinks_candidates": resolve_candidates(arm), "spread_margin_mult": 1.0}
            cfg = SimConfig(costs=costs, policy="cost_aware" if arm == "lock" else "exclusive_links", project_soc=True,
                            forecast="precomputed", info_set="published", precomputed_fans=fans,
                            price_impact_eur_mwh_per_mw=k, impact_aware_planning=(n > 0), **kw)
            s = run_simulation(scen, cfg)
            act = s["actions"]
            thr = float(act["grid_in_mwh"].sum() + act["grid_out_mwh"].sum())
            log = (s.get("exclusive_links") or {}).get("log") or []
            oc = Counter(e.get("outcome") for e in log)
            chosen = Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted")
            nalt = [e.get("n_alternatives") for e in log if e.get("n_alternatives") is not None]
            dn = _daily(s, costs)
            dnet[(arm, n)] = dn
            r = {"arm": arm, "fleet_mw": n, "k": k, "n_candidates": 1 if arm == "lock" else len(kw["xlinks_candidates"]),
                 "net_eur": float(s["pnl"]["ml_net_eur"]), "net_eur_per_day": float(dn.mean()), "throughput_mwh": thr,
                 "net_loss_days": int((dn < -1e-9).sum()), "outcomes": dict(oc), "chosen": dict(chosen.most_common()),
                 "mean_submitted_alternatives": (sum(nalt) / len(nalt)) if nalt else None,
                 "max_submitted_alternatives": max(nalt) if nalt else None}
            rows.append(r)
            print(f"N={n:5d} {arm:9s} net {r['net_eur']:9.0f} thr {thr:7.0f} alts {r['mean_submitted_alternatives']} "
                  f"{dict(chosen.most_common(6))} {time.time()-t0:.0f}s", flush=True)
            del s
            gc.collect()
    cis = {"0": {"PRIMARY_ext13_minus_all6": _ci(dnet[("ext13", 0)], dnet[("all6", 0)]),
                 "ext13_minus_lock": _ci(dnet[("ext13", 0)], dnet[("lock", 0)]),
                 "all6_minus_lock": _ci(dnet[("all6", 0)], dnet[("lock", 0)]),
                 **{f"{a}_minus_all6": _ci(dnet[(a, 0)], dnet[("all6", 0)]) for a in ("shift", "quantile", "vol")}},
           "1000": {"ext13_minus_all6": _ci(dnet[("ext13", 1000)], dnet[("all6", 1000)]),
                    "ext13_minus_lock": _ci(dnet[("ext13", 1000)], dnet[("lock", 1000)]),
                    "all6_minus_lock": _ci(dnet[("all6", 1000)], dnet[("lock", 1000)])}}
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "pre_declared": PRE_DECLARED,
           "candidates": {a: list(resolve_candidates(a)) for a in ("all6", "shift", "quantile", "vol", "ext13")},
           "slope_proxy_linear": sl, "arms": rows, "daily_net_ci": cis,
           "ci_note": "daily net = cash at (impacted) prices - fee - ASSUMED wear 5 EUR/MWh; 7-day moving-block bootstrap, 1000 draws, 95 %, seed 0",
           "assumed": "price taker at N=0; linear own-impact slope PROXY at N=1000; p25/p75 linear interpolation of the fan; no PRB; hourly blocks",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "xlinks_candidates_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    pd.DataFrame({f"{a}|N={n}": v for (a, n), v in dnet.items()}).to_csv(OUT / "xlinks_candidates_sim_daily_net.csv", float_format="%.2f")
    plot(res)
    print(json.dumps(cis, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    df = pd.DataFrame(res["arms"])
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.3))
    lab = [f"{a}\n{n} MW" for a, n in zip(df.arm, df.fleet_mw)]
    ax[0].bar(range(len(df)), df.net_eur / 1e3, color=["#4C78A8" if a == "lock" else "#E45756" if a == "ext13" else "#BAB0AC" for a in df.arm])
    ax[0].set_xticks(range(len(df)), lab, fontsize=7)
    ax[0].set_ylabel("Net per 1 MW unit after fee + wear (k EUR/yr)")
    ax[0].set_ylim(df.net_eur.min() / 1e3 * 0.9, df.net_eur.max() / 1e3 * 1.03)
    ax[0].grid(axis="y", alpha=0.3)
    ex = next(r for r in res["arms"] if r["arm"] == "ext13" and r["fleet_mw"] == 0)
    ch = pd.Series(ex["chosen"]).sort_values()
    ax[1].barh(ch.index, ch.values, color="#E45756")
    ax[1].set_xlabel("Days accepted (ext13, N = 0)")
    ax[1].grid(axis="x", alpha=0.3)
    fig.suptitle("GridPilot v0.22.0 - expanded Exclusive Links candidate generators (paper trading only)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "xlinks_candidates_sim.png", dpi=130)


if __name__ == "__main__":
    raise SystemExit(main())

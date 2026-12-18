#!/usr/bin/env python3
"""Slope by residual-load bucket: a calibrated non-linear price-impact PROXY (v0.21.0).

Paper trading only: no orders, no exchange connectivity.

v0.19.0/v0.20.0 used one linear slope (3.57 EUR/MWh per GW, pre-window). The merit-order curve is not
linear, so here the within-day slope is estimated separately in five equal-count buckets of the TSO
day-ahead residual-load forecast (bucket edges = pre-window quintiles). Each hour gets
k_t = slope(bucket of its residual-load forecast) x fleet MW. The forecast is published before the
auction, so k_t uses no information from after gate closure.

Arms (impact-aware planning, as recommended in v0.20.0): lock and Exclusive Links (all6, m=1).
  linear  = constant k (v0.20.0)
  bucket  = per-hour k_t
Pre-declared before the run (fleet N = 1,000 MW):
  (a) lock bucket minus lock linear        (does the bucket slope change the lock result?)
  (b) xlinks bucket minus lock bucket      (does the Exclusive Links edge survive the bucket slope?)

    python packages/simulator/scripts/run_bucket_impact_sim.py     # ~10 replays, ~10 min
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
from gridpilot_forecast.price_impact import (  # noqa: E402
    bucket_edges, bucket_slopes, hourly_impact_series, per_unit_impact, residual_load_forecast)
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402
from run_price_impact_sim import ALL6, _daily, slope_proxy  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
FLEETS_MW = (1000, 2000)
N_BUCKETS = 5
PRE_DECLARED = {"fleet_mw": 1000, "a": "lock|bucket minus lock|linear", "b": "xlinks|bucket minus lock|bucket"}


def bucket_proxy() -> tuple[dict, pd.Series]:
    d = pd.read_csv(CACHE, parse_dates=["time_utc"]).set_index("time_utc")
    d.index = d.index.tz_convert("Europe/Berlin")
    rl = residual_load_forecast(d)
    pre = d.index < pd.Timestamp(START, tz="Europe/Berlin")
    edges = bucket_edges(rl[pre].dropna(), N_BUCKETS)
    est = bucket_slopes(d.loc[pre, "price"], rl[pre], edges)
    win = bucket_slopes(d.loc[~pre, "price"], rl[~pre], edges)
    est["in_window_check_slopes_eur_mwh_per_gw"] = win["slopes_eur_mwh_per_gw"]
    est["sample"] = f"{d.index[pre][0].date()} -> {d.index[pre][-1].date()} (before the sim window)"
    return est, rl


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    sl = slope_proxy()
    slope = sl["slope_eur_mwh_per_mw"]
    bk, rl = bucket_proxy()
    print("bucket slopes EUR/MWh/GW:", [round(x, 2) for x in bk["slopes_eur_mwh_per_gw"]],
          "in-window:", [round(x, 2) for x in bk["in_window_check_slopes_eur_mwh_per_gw"]], flush=True)
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, dnet = [], {}
    for n in (0,) + FLEETS_MW:
        k = per_unit_impact(slope, n)
        kser = hourly_impact_series(rl, np.asarray(bk["edges_mw"]), bk["slopes_eur_mwh_per_mw"], n) if n else None
        if kser is not None:
            kser.index = kser.index.tz_convert("UTC")
        for arm, pol, kw in (("lock", "cost_aware", {}),
                             ("xlinks", "exclusive_links", {"xlinks_candidates": ALL6, "spread_margin_mult": 1.0})):
            for model in (("linear",) if n == 0 else ("linear", "bucket")):
                cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                                precomputed_fans=fans, price_impact_eur_mwh_per_mw=k, impact_aware_planning=(n > 0),
                                price_impact_series=(kser if model == "bucket" else None), **kw)
                s = run_simulation(scen, cfg)
                act = s["actions"]
                thr = float(act["grid_in_mwh"].sum() + act["grid_out_mwh"].sum())
                q = act["grid_in_mwh"] - act["grid_out_mwh"]
                krow = act["impact_k"] if "impact_k" in act else k
                dn = _daily(s, costs)
                key = f"{arm}|{model}"
                dnet[(key, n)] = dn
                r = {"arm": key, "fleet_mw": n, "k_linear": k, "net_eur": float(s["pnl"]["ml_net_eur"]),
                     "throughput_mwh": thr, "own_impact_cost_eur": float((krow * q * q).sum()),
                     "mean_abs_position_mw_when_active": float(q.abs()[q.abs() > 1e-6].mean()),
                     "net_loss_days": int((dn < -1e-9).sum())}
                rows.append(r)
                print(f"N={n:5d} {key:14s} net {r['net_eur']:9.0f} thr {thr:7.0f} impact {r['own_impact_cost_eur']:8.0f} "
                      f"{time.time()-t0:.0f}s", flush=True)
                del s
                gc.collect()
    cis = {}
    for n in FLEETS_MW:
        cis[str(n)] = {
            "a_lock_bucket_minus_lock_linear": block_bootstrap_mean_diff_ci(dnet[("lock|bucket", n)], dnet[("lock|linear", n)], block=7, n_boot=400, alpha=0.10, seed=0),
            "b_xlinks_bucket_minus_lock_bucket": block_bootstrap_mean_diff_ci(dnet[("xlinks|bucket", n)], dnet[("lock|bucket", n)], block=7, n_boot=400, alpha=0.10, seed=0),
            "xlinks_bucket_minus_xlinks_linear": block_bootstrap_mean_diff_ci(dnet[("xlinks|bucket", n)], dnet[("xlinks|linear", n)], block=7, n_boot=400, alpha=0.10, seed=0),
            "xlinks_linear_minus_lock_linear": block_bootstrap_mean_diff_ci(dnet[("xlinks|linear", n)], dnet[("lock|linear", n)], block=7, n_boot=400, alpha=0.10, seed=0),
        }
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END],
           "slope_proxy_linear": sl, "bucket_proxy": bk, "pre_declared": PRE_DECLARED, "arms": rows,
           "daily_net_ci": cis,
           "ci_note": "daily net = cash at impacted prices - fee - ASSUMED wear; 7-day moving-block bootstrap, 400 draws, 90 %, seed 0",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "bucket_impact_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    pd.DataFrame({f"{a}|N={n}": v for (a, n), v in dnet.items()}).to_csv(OUT / "bucket_impact_sim_daily_net.csv", float_format="%.2f")
    plot(res)
    print(pd.DataFrame(rows).round(3).to_string())
    print(json.dumps(cis, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    bk = res["bucket_proxy"]
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.3))
    nb = len(bk["slopes_eur_mwh_per_gw"])
    xs = np.arange(nb)
    ax[0].bar(xs - 0.2, bk["slopes_eur_mwh_per_gw"], 0.4, color="#4C78A8", label="pre-window (used)")
    ax[0].bar(xs + 0.2, bk["in_window_check_slopes_eur_mwh_per_gw"], 0.4, color="#BAB0AC", label="sim window (check)")
    ax[0].axhline(res["slope_proxy_linear"]["slope_eur_mwh_per_gw"], color="k", ls="--", lw=1, label="linear pre-window")
    e = [-np.inf] + bk["edges_mw"] + [np.inf]
    ax[0].set_xticks(xs, [f"Q{j+1}" for j in range(nb)])
    ax[0].set_xlabel("Residual-load forecast quintile (low -> high)")
    ax[0].set_ylabel("Slope PROXY (EUR/MWh per GW)")
    ax[0].legend(fontsize=7)
    ax[0].grid(axis="y", alpha=0.3)
    df = pd.DataFrame(res["arms"])
    labels, vals = [], []
    for n in FLEETS_MW:
        for arm in ("lock|linear", "lock|bucket", "xlinks|linear", "xlinks|bucket"):
            labels.append(f"{arm}\n{n} MW")
            vals.append(float(df[(df.arm == arm) & (df.fleet_mw == n)].net_eur.iloc[0]) / 1e3)
    ax[1].bar(range(len(vals)), vals, color=["#4C78A8", "#72B7B2", "#E45756", "#F2A2A0"] * len(FLEETS_MW))
    ax[1].set_xticks(range(len(vals)), labels, fontsize=7)
    ax[1].set_ylabel("Net per 1 MW unit after fee + wear (k EUR/yr)")
    ax[1].set_ylim(0, max(vals) * 1.15)
    ax[1].grid(axis="y", alpha=0.3)
    fig.suptitle("GridPilot v0.21.0 - price-impact slope by residual-load bucket (paper trading only; PROXY)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "bucket_impact_sim.png", dpi=130)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Price-impact stress test of the lock and of Exclusive Links (v0.19.0).

Paper trading only: no orders, no exchange connectivity.

Every earlier result assumes a price taker. Here the simulated 1 MW / 2 MWh unit stands for one of
N identical units bidding as one portfolio. Each MW of the unit's net position moves the DE-LU DA
price by k = slope x N. The slope is a data-derived PROXY: the within-day OLS slope of the DA price
on the TSO day-ahead residual-load forecast, estimated only on hours *before* the simulation window
(2023-01-01 -> 2025-10-31). The lock (hourly price-taking orders) pays p + k q on every tick. The
Exclusive Links family is cleared on each alternative's own impacted prices, so the exchange can
pick a smaller cycle or none. The "taker-choice repriced" rows keep the price-taker choice and only
reprice it, which shows how much of the stress the impact-aware clearing absorbs.

Pre-declared before the run: the headline comparison is xlinks all6 m=1 minus the lock at
N = 1,000 MW with the central slope.

    python packages/simulator/scripts/run_price_impact_sim.py     # 14 replays, ~10 min, < 0.5 GB
    python packages/simulator/scripts/run_price_impact_sim.py --plot-only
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
from gridpilot_forecast.price_impact import impact_cost, per_unit_impact, residual_load_forecast, within_day_slope  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
ALL6 = ("lock", "early", "late", "p10", "p90", "one_cycle")
FLEETS_MW = (0, 1, 100, 250, 500, 1000, 2000)
PRE_DECLARED = {"fleet_mw": 1000, "comparison": "xlinks all6|m=1 minus lock"}
V018 = {"lock": 74_295.0, "xlinks all6|m=1": 78_065.0}


def slope_proxy() -> dict:
    d = pd.read_csv(CACHE, parse_dates=["time_utc"]).set_index("time_utc")
    d.index = d.index.tz_convert("Europe/Berlin")
    rl = residual_load_forecast(d)
    pre = d.index < pd.Timestamp(START, tz="Europe/Berlin")
    est = within_day_slope(d.loc[pre, "price"], rl[pre])
    win = within_day_slope(d.loc[~pre, "price"], rl[~pre])  # reported only, not used
    est.update({"sample": f"{d.index[pre][0].date()} -> {d.index[pre][-1].date()} (before the sim window)",
                "regressor": "TSO DA residual-load forecast = load_fc - solar_fc - wind_on_fc - wind_off_fc",
                "in_window_check_eur_mwh_per_gw": win["slope_eur_mwh_per_gw"]})
    return est


def _daily(s: dict, costs, col: str = "price_eff") -> pd.Series:
    act = s["actions"]
    gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
    px = act[col].fillna(0.0).to_numpy()
    add = costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    net = px * (gout - gin) - add * (gin + gout)
    day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date.to_numpy()
    return pd.Series(net, index=day).groupby(level=0).sum()


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    sl = slope_proxy()
    slope = sl["slope_eur_mwh_per_mw"]
    print(f"slope proxy {sl['slope_eur_mwh_per_gw']:.3f} EUR/MWh per GW on {sl['hours']} h (window check "
          f"{sl['in_window_check_eur_mwh_per_gw']:.3f})", flush=True)
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, dnet, taker_actions = [], {}, {}
    for n in FLEETS_MW:
        k = per_unit_impact(slope, n)
        for arm, pol, kw in (("lock", "cost_aware", {}),
                             ("xlinks all6|m=1", "exclusive_links", {"xlinks_candidates": ALL6, "spread_margin_mult": 1.0})):
            cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                            precomputed_fans=fans, price_impact_eur_mwh_per_mw=k, **kw)
            s = run_simulation(scen, cfg)
            act = s["actions"]
            thr = float(act["grid_in_mwh"].sum() + act["grid_out_mwh"].sum())
            log = (s.get("exclusive_links") or {}).get("log") or []
            oc = Counter(e["outcome"] for e in log)
            chosen = Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted")
            dn = _daily(s, costs)
            dnet[(arm, n)] = dn
            if n == 0:
                taker_actions[arm] = act[["grid_in_mwh", "grid_out_mwh", "pf_grid_in_mwh", "pf_grid_out_mwh"]].copy()
            r = {"arm": arm, "fleet_mw": n, "k_eur_mwh_per_mw": k, "clearing": "impact-aware" if pol == "exclusive_links" else "hourly orders",
                 "net_eur": float(s["pnl"]["ml_net_eur"]), "pf_net_eur_fixed_dispatch": float(s["pnl"]["perfect_foresight_net_eur"]),
                 "throughput_mwh": thr, "efc": thr / 4.0, "own_impact_cost_eur": impact_cost(act["grid_in_mwh"], act["grid_out_mwh"], k),
                 "net_loss_days": int((dn < -1e-9).sum()), "outcomes": dict(oc), "chosen": {str(a): b for a, b in chosen.items()}}
            r["capture_pct"] = 100 * r["net_eur"] / r["pf_net_eur_fixed_dispatch"] if r["pf_net_eur_fixed_dispatch"] else None
            rows.append(r)
            print(f"N={n:5d} k={k:7.4f} {arm:16s} net {r['net_eur']:9.0f} thr {thr:7.0f} impact {r['own_impact_cost_eur']:8.0f} "
                  f"{dict(oc)} {dict(chosen)}  {time.time()-t0:.0f}s", flush=True)
            del s
            gc.collect()
    # price-taker choice repriced (dispatch fixed at the k = 0 run; exact for the lock by construction)
    taker_net = {r["arm"]: r["net_eur"] for r in rows if r["fleet_mw"] == 0}
    repriced = []
    for n in FLEETS_MW:
        k = per_unit_impact(slope, n)
        for arm, act in taker_actions.items():
            repriced.append({"arm": arm + " (taker choice repriced)", "fleet_mw": n, "k_eur_mwh_per_mw": k,
                             "net_eur": taker_net[arm] - impact_cost(act["grid_in_mwh"], act["grid_out_mwh"], k)})
    cis = {}
    for n in FLEETS_MW:
        cis[str(n)] = block_bootstrap_mean_diff_ci(dnet[("xlinks all6|m=1", n)], dnet[("lock", n)], block=7, n_boot=400,
                                                   alpha=0.10, seed=0)
    df = pd.DataFrame(rows)
    rp = pd.DataFrame(repriced)
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published", "fundamentals_vintage": "lag1-res",
           "forecast": "precomputed ML lag1-res fans (v0.13.0 dump)",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "slope_proxy": sl, "pre_declared": PRE_DECLARED,
           "impact_model": "linear own-volume impact k = slope x fleet MW per MW of the simulated unit's net position; "
                           "every settled tick at p + k q; Exclusive Links cleared on each alternative's impacted prices; "
                           "PROXY slope (reduced form), not an observed bid-curve slope; PF oracle dispatch fixed (no re-optimisation)",
           "v018_reference_net_eur": V018, "arms": rows, "taker_choice_repriced": repriced,
           "daily_net_ci_xlinks_minus_lock": cis,
           "ci_note": "daily net = cash at impacted prices - fee - ASSUMED wear; 7-day moving-block bootstrap, 400 draws, 90 %, seed 0",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "price_impact_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    pd.DataFrame({f"{a}|N={n}": v for (a, n), v in dnet.items()}).to_csv(OUT / "price_impact_sim_daily_net.csv", float_format="%.2f")
    plot(res)
    print(df[["arm", "fleet_mw", "k_eur_mwh_per_mw", "net_eur", "throughput_mwh", "own_impact_cost_eur", "capture_pct", "net_loss_days"]].round(2).to_string())
    print(rp.round(1).to_string())
    print(json.dumps(cis, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    df = pd.DataFrame(res["arms"])
    rp = pd.DataFrame(res["taker_choice_repriced"])
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.3))
    for arm, col in (("lock", "#4C78A8"), ("xlinks all6|m=1", "#E45756")):
        s = df[df.arm == arm]
        ax[0].plot(s.fleet_mw, s.net_eur / 1e3, marker="o", color=col, label=f"{arm} (impact-aware)" if "xlinks" in arm else arm)
    s = rp[rp.arm == "xlinks all6|m=1 (taker choice repriced)"]
    ax[0].plot(s.fleet_mw, s.net_eur / 1e3, ls="--", color="#E45756", alpha=0.6, label="xlinks, taker choice repriced")
    ax[0].set_xscale("symlog", linthresh=1)
    ax[0].set_xlabel("Fleet bidding as one portfolio (MW, symlog)")
    ax[0].set_ylabel("Net per 1 MW unit after fee + wear (k€/yr)")
    ax[0].set_title("Net vs fleet size, slope proxy %.2f €/MWh per GW" % res["slope_proxy"]["slope_eur_mwh_per_gw"], fontsize=9)
    ax[0].legend(fontsize=7)
    ax[0].grid(alpha=0.3)
    ci = res["daily_net_ci_xlinks_minus_lock"]
    n = [int(x) for x in ci]
    m = np.array([ci[x]["mean_diff"] for x in ci])
    lo = np.array([ci[x]["ci_low"] for x in ci])
    hi = np.array([ci[x]["ci_high"] for x in ci])
    ax[1].errorbar(range(len(n)), m, yerr=[m - lo, hi - m], fmt="o", capsize=3, color="#E45756")
    ax[1].axhline(0, color="k", lw=0.8)
    ax[1].set_xticks(range(len(n)), [str(x) for x in n])
    ax[1].set_xlabel("Fleet MW")
    ax[1].set_ylabel("xlinks all6 - lock, €/day (90 % block-bootstrap CI)")
    ax[1].set_title("Exclusive Links advantage under own price impact", fontsize=9)
    ax[1].grid(alpha=0.3)
    fig.suptitle("GridPilot v0.19.0 - price-impact stress test (paper trading only, no orders; slope = PROXY)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "price_impact_sim.png", dpi=130)


if __name__ == "__main__":
    if "--plot-only" in sys.argv:
        plot(json.loads((OUT / "price_impact_sim.json").read_text()))
        raise SystemExit(0)
    raise SystemExit(main())

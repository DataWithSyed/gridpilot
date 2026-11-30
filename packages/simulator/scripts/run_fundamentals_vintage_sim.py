#!/usr/bin/env python3
"""Fundamentals publication-time test of the ML gate-closure path (v0.13.0; paper only, no orders).

v0.12.0 fed the ML forecaster the cached (latest) Energy-Charts TSO day-ahead forecasts. The
day-ahead wind and solar forecasts are only due by 18:00 on D-1 (Reg. (EU) 543/2013 Art. 14(1)(d) with 14(2)(d)),
after the 12:00 SDAC gate, so the 79,130 € figure could contain look-ahead. This script bounds it:

* ml | latest   - v0.12.0 arm (must reproduce 79,130 € net)
* ml | lag1-res - wind/solar forecasts for D replaced by those issued for D-1 (public at the gate);
                  load forecast kept (due 2 h before gate closure, Art. 6(2)(b); later revisions possible)
* ml | lag1-all - load forecast lagged as well (most conservative)
* ml | none     - price-only ML (no fundamentals)

Same window, costs and 100 warm-up days as run_ml_forecast_sim.py.

    python packages/simulator/scripts/run_fundamentals_vintage_sim.py   # ~4 x 8-15 min, single core, < 1.5 GB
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
import pandas as pd  # noqa: E402

from gridpilot_backtest.costs import SOURCED_COSTS  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_forecast.gate_forecast import fundamentals_from_cache, lag_fundamentals  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP, forecast_skill  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
ARMS = ("latest", "lag1-res", "lag1-all", "none")
V012_ML_NET = 79_130.0  # benchmarks/ml_forecast_sim.json, arm ml|published (rounded)


def main() -> int:
    t0 = time.time()
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    prices = scen.prices.copy()
    prices.index = pd.DatetimeIndex([pd.Timestamp(t).tz_convert("Europe/Berlin") for t in prices.index])
    fund = fundamentals_from_cache(CACHE)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    rows, daily, equity = {}, {}, {}
    only = sys.argv[1:] or ARMS
    for v in only:
        cfg = SimConfig(costs=costs, policy="cost_aware", project_soc=True, forecast="ml",
                        info_set="published", fundamentals=lag_fundamentals(fund, v))
        s = run_simulation(scen, cfg)
        act = s["actions"]
        gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
        px = act["price"].fillna(0.0).to_numpy()
        thr = gin + gout
        cash = px * (gout - gin) - costs.fee_eur_per_mwh * thr
        day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date.to_numpy()
        daily[v] = pd.Series(cash, index=day).groupby(level=0).sum()
        equity[v] = daily[v].cumsum()
        r = {"vintage": v, "market_cash_net_fee_eur": float(cash.sum()),
             "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]),
             "efc": float(thr.sum() / (2 * 2.0)),
             "pf_oracle_net_eur": float(s["pnl"]["perfect_foresight_net_eur"]),
             "killed": bool(s["risk"]["killed"]), **forecast_skill(s, prices)}
        r["capture_vs_pf_net_pct"] = 100 * r["net_after_wear_and_fee_eur"] / r["pf_oracle_net_eur"]
        rows[v] = r
        pd.DataFrame({"cash": daily[v]}).to_csv(OUT / f"fund_vintage_daily_{v}.csv")
        print(f"{v:9s} net {r['net_after_wear_and_fee_eur']:9.0f} EFC {r['efc']:6.1f} MAE {r['mae_p50_eur_mwh']:.2f} "
              f"cov {r['coverage_p10_p90']:.3f}  {time.time() - t0:.0f}s", flush=True)
        del s, act
        gc.collect()
    # allow resuming: pick up daily series of arms run in an earlier call
    for v in ARMS:
        f = OUT / f"fund_vintage_daily_{v}.csv"
        if v not in daily and f.exists():
            d = pd.read_csv(f, index_col=0)["cash"]
            d.index = pd.to_datetime(d.index).date
            daily[v] = d
    prev = OUT / "fund_vintage_sim.json"
    if prev.exists():
        for k, r in json.loads(prev.read_text())["arms"].items():
            rows.setdefault(k, r)
    if not all(v in rows for v in ARMS):
        print("partial run stored; re-run the remaining arms")
        prev.write_text(json.dumps({"arms": rows}, indent=2) + "\n")
        return 0
    ci = {}
    for a, b in (("lag1-res", "latest"), ("lag1-all", "latest"), ("none", "latest"),
                 ("lag1-res", "none"), ("lag1-all", "none")):
        ci[f"{a} minus {b}"] = block_bootstrap_mean_diff_ci(daily[a], daily[b], block=7, n_boot=400, alpha=0.10, seed=0)
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "vintage_rule": "lag1 = forecast issued for D-1 used for D (published by 18:00 D-2)",
           "regulation": {"load_fc": "Reg. (EU) 543/2013 Art. 6(1)(b) / 6(2)(b): no later than 2 h before DA gate closure, updated on significant changes",
                          "wind_solar_fc": "Reg. (EU) 543/2013 Art. 14(1)(d) / 14(2)(d): no later than 18:00 Brussels time D-1, intraday updates"},
           "arms": rows, "daily_cash_ci": ci, "v012_ml_published_net_eur": V012_ML_NET,
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    prev.write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    fig, ax = plt.subplots(figsize=(9, 4.2))
    for v, d in daily.items():
        ax.plot(pd.to_datetime(list(d.index)), d.cumsum().values / 1e3, label=f"ml | {v}")
    ax.set_ylabel("Cumulative market cash net of fee (k€)")
    ax.set_title("ML gate-closure path by fundamentals vintage, DE-LU 2025-11-01 → 2026-10-30 (paper only)")
    ax.legend(); ax.grid(alpha=0.3); fig.tight_layout(); fig.savefig(OUT / "fund_vintage_sim.png", dpi=130)
    lines = ["# Fundamentals vintage test of the ML gate-closure path (paper only)", "",
             f"Window {START} → {END}, {WARMUP} warm-up days, published D-1 info set, cost-aware LP locked at 12:00 D-1, "
             "fee 0.015 €/MWh (sourced), wear 5 €/MWh (ASSUMED), 1 MW / 2 MWh.", "",
             "| Vintage | Net after wear + fee (€) | % of PF | EFC | P50 MAE (€/MWh) | P10-P90 coverage |", "|---|---|---|---|---|---|"]
    for v in ARMS:
        r = rows[v]
        lines.append(f"| `{v}` | {r['net_after_wear_and_fee_eur']:,.0f} | {r['capture_vs_pf_net_pct']:.1f} % | {r['efc']:.1f} | "
                     f"{r['mae_p50_eur_mwh']:.2f} | {r['coverage_p10_p90']:.3f} |")
    lines += ["", "Daily market-cash differences (7-day block bootstrap, 400 draws, 90 % CI):"]
    lines += [f"- {k}: {c['mean_diff']:+.2f} €/day [{c['ci_low']:.2f}, {c['ci_high']:.2f}]" for k, c in ci.items()]
    lines += ["", "![vintages](fund_vintage_sim.png)", "", "Paper trading only. No exchange connectivity, no orders."]
    (OUT / "FUND_VINTAGE_SIM.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

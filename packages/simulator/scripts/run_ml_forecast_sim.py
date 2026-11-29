#!/usr/bin/env python3
"""ML forecaster inside the tick-by-tick paper simulator (v0.12.0; paper only, no orders).

Replays the Energy-Charts DE-LU day-ahead year 2025-11-01 → 2026-10-30 hour by hour with the
cost-aware schedule locked at gate closure (12:00 Europe/Berlin, D-1), sourced fee 0.015 €/MWh
and the (still ASSUMED) 5 €/MWh wear preset, 100 warm-up days visible to the forecaster only.

Arms (forecast | information set at gate closure):

* rolling90 | strict    - pre-0.12 simulator default (reproduces EFC_BUDGET_SIM `wear5|none`)
* rolling90 | published - same forecaster, but the whole of D-1 is visible (public since ~12:45 D-2)
* ml | published        - the published ML ensemble (LEAR-lite + quantile GBM, TSO day-ahead
                          fundamentals, rolling CQR, 90-day lookback, weekly refits)
* ml | published | no-warmup - same, without the 100 warm-up days (as in the batch run)

The batch ML figure (65,473 € net, packages/forecast/results/sourced_fees_backtest.json) is quoted as a
reference: that run re-solves the LP every hour of D with the realised price of the current hour pinned,
i.e. it is not locked at gate closure.

    python packages/simulator/scripts/run_ml_forecast_sim.py      # ~8 min, single core, < 1.5 GB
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
from _srcpaths import add_src_paths  # noqa: E402

add_src_paths(ROOT)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from gridpilot_backtest.costs import SOURCED_COSTS  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_forecast.gate_forecast import fundamentals_from_cache  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402

CACHE = ROOT / "packages" / "forecast" / "data" / "cache" / "de_lu_hourly.csv.gz"
START, END, WARMUP = "2025-11-01", "2026-10-30 23:00", 100
OUT = ROOT / "packages" / "simulator" / "benchmarks"
ARMS = {
    "rolling90|strict": dict(forecast="rolling90", info_set="strict"),
    "rolling90|published": dict(forecast="rolling90", info_set="published"),
    "ml|published": dict(forecast="ml", info_set="published"),
    # Same as the batch run: no warm-up, so the first 21 days fall back to the naive forecast and the
    # 90-day lookback only fills up during the window.
    "ml|published|no-warmup": dict(forecast="ml", info_set="published", warmup=0),
}
BATCH_ML_NET = 65_473.16  # sourced_fees_backtest.json ml_cost_aware_forecast_driven_lp_sourced (hourly re-opt)


def forecast_skill(summary: dict, prices: pd.Series) -> dict:
    err, cov, width = [], [], []
    for day, f in summary["forecasts"].items():
        idx = pd.DatetimeIndex(pd.to_datetime(f["index"], utc=True)).tz_convert("Europe/Berlin")
        y = prices.reindex(idx).to_numpy(float)
        p10, p50, p90 = (np.asarray(f[k], float) for k in ("p10", "p50", "p90"))
        ok = np.isfinite(y)
        err.append(np.abs(p50[ok] - y[ok]))
        cov.append((y[ok] >= p10[ok]) & (y[ok] <= p90[ok]))
        width.append(p90[ok] - p10[ok])
    e, c, w = (np.concatenate(v) for v in (err, cov, width))
    return {"mae_p50_eur_mwh": float(e.mean()), "coverage_p10_p90": float(c.mean()),
            "mean_width_eur_mwh": float(w.mean()), "n_hours": int(len(e))}


def main() -> int:
    t0 = time.time()
    scens = {w: load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=w) for w in (WARMUP, 0)}
    scen = scens[WARMUP]
    prices = scen.prices.copy()
    prices.index = pd.DatetimeIndex([pd.Timestamp(t).tz_convert("Europe/Berlin") for t in prices.index])
    fund = fundamentals_from_cache(CACHE)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    rows, daily, equity = {}, {}, {}
    for name, a in ARMS.items():
        cfg = SimConfig(costs=costs, policy="cost_aware", project_soc=True, forecast=a["forecast"],
                        info_set=a["info_set"], fundamentals=fund if a["forecast"] == "ml" else None)
        s = run_simulation(scens[a.get("warmup", WARMUP)], cfg)
        act = s["actions"]
        gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
        px = act["price"].fillna(0.0).to_numpy()
        thr = gin + gout
        cash = px * (gout - gin) - costs.fee_eur_per_mwh * thr
        day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date.to_numpy()
        daily[name] = pd.Series(cash, index=day).groupby(level=0).sum()
        equity[name] = daily[name].cumsum()
        r = {"forecast": a["forecast"], "info_set": a["info_set"], "warmup_days": a.get("warmup", WARMUP),
             "market_cash_net_fee_eur": float(cash.sum()),
             "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]),
             "efc": float(thr.sum() / (2 * 2.0)),
             "pf_oracle_net_eur": float(s["pnl"]["perfect_foresight_net_eur"]),
             "killed": bool(s["risk"]["killed"]), "net_drawdown_breached": bool(s["risk"]["net_drawdown_breached"]),
             **forecast_skill(s, prices)}
        r["capture_vs_pf_net_pct"] = 100 * r["net_after_wear_and_fee_eur"] / r["pf_oracle_net_eur"]
        rows[name] = r
        print(f"{name:20s} net {r['net_after_wear_and_fee_eur']:9.0f}  cash {r['market_cash_net_fee_eur']:9.0f}  "
              f"EFC {r['efc']:6.1f}  MAE {r['mae_p50_eur_mwh']:.2f}  cov {r['coverage_p10_p90']:.3f}  {time.time()-t0:.0f}s",
              flush=True)
        del s, act
        gc.collect()
    ci = {}
    for a, b in (("rolling90|published", "rolling90|strict"), ("ml|published", "rolling90|published"),
                 ("ml|published", "rolling90|strict"), ("ml|published", "ml|published|no-warmup")):
        ci[f"{a} minus {b}"] = block_bootstrap_mean_diff_ci(daily[a], daily[b], block=7, n_boot=400, alpha=0.10, seed=0)
    ml = rows["ml|published"]["net_after_wear_and_fee_eur"]
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "policy": "cost_aware (locked at gate closure, projected midnight SoC)",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "cash_definition": "net_after_wear_and_fee = simulator ml_net_eur; daily CIs on market cash net of fee",
           "arms": rows, "daily_cash_ci": ci,
           "batch_reference": {"ml_cost_aware_hourly_reopt_net_eur": BATCH_ML_NET,
                               "source": "packages/forecast/results/sourced_fees_backtest.json",
                               "note": "batch strategy re-solves every hour of D with the current realised price pinned (not locked at gate closure)"},
           "gap_batch_minus_sim_ml_eur": BATCH_ML_NET - ml, "elapsed_s": time.time() - t0,
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ml_forecast_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")

    fig, ax = plt.subplots(figsize=(9, 4.2))
    for name, eq in equity.items():
        ax.plot(pd.to_datetime(eq.index), eq.values / 1e3, label=name)
    ax.set_ylabel("Cumulative market cash net of fee (k€)")
    ax.set_title("Paper simulator, DE-LU DA 2025-11-01 → 2026-10-30, schedule locked at gate closure (paper only)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "ml_forecast_sim.png", dpi=130)

    lines = ["# ML forecaster in the tick-by-tick paper simulator (paper only)", "",
             f"Window {START} → {END}, Energy-Charts DE-LU day-ahead (CC BY 4.0), {WARMUP} warm-up days visible to the "
             "forecaster only. Cost-aware LP locked at gate closure 12:00 Europe/Berlin on D-1, D+1 planned from the projected "
             "midnight SoC. Sourced fee 0.015 €/MWh; wear 5 €/MWh (ASSUMED preset). 1 MW / 2 MWh.", "",
             "| Arm | Forecast | Info set | Warm-up days | Net after wear + fee (€) | % of PF oracle | Market cash net of fee (€) | EFC | P50 MAE (€/MWh) | P10-P90 coverage | Mean width (€/MWh) |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, r in rows.items():
        lines.append(f"| `{n}` | {r['forecast']} | {r['info_set']} | {r['warmup_days']} | {r['net_after_wear_and_fee_eur']:,.0f} | {r['capture_vs_pf_net_pct']:.1f} % | "
                     f"{r['market_cash_net_fee_eur']:,.0f} | {r['efc']:.1f} | {r['mae_p50_eur_mwh']:.2f} | {r['coverage_p10_p90']:.3f} | {r['mean_width_eur_mwh']:.1f} |")
    lines += ["", f"Perfect-foresight oracle (net, labelled, uses look-ahead): {rows['ml|published']['pf_oracle_net_eur']:,.0f} €.",
              f"Batch ML reference: {BATCH_ML_NET:,.0f} € net (re-solves every hour of D with the realised current-hour price pinned; "
              f"not a gate-closure lock). Gap batch − simulator ML: {BATCH_ML_NET - ml:,.0f} €.", "",
              "Daily market-cash differences (7-day block bootstrap, 400 draws, 90 % CI):"]
    lines += [f"- {k}: {v['mean_diff']:+.2f} €/day [{v['ci_low']:.2f}, {v['ci_high']:.2f}]" for k, v in ci.items()]
    lines += ["", "![equity](ml_forecast_sim.png)", "",
              "Paper trading only. No exchange connectivity, no orders. Not real-money performance."]
    (OUT / "ML_FORECAST_SIM.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Risk-neutral scenario LP ablation (v0.29.0). Paper trading only.

v0.28.0 found that the risk-neutral scenario LP beats the P50 impact-aware baseline. It changed two inputs
at once: a causal forecast-bias correction (mean past error by clock hour over 20 of the previous 60 days)
and a recent impact slope (mean of the same days' daily PROXY slopes). This script separates them with the
unchanged v0.28.0 data, battery, costs and windows.

Pre-declared primary comparison (fixed before the run): W2, 1,000 MW, fixed-impact settlement,
bias_hourly minus p50_fixed. Everything else is secondary.

    python packages/simulator/scripts/run_scenario_ablation_sim.py
    python packages/simulator/scripts/run_scenario_ablation_sim.py --limit 3   # smoke run, no files written
"""
from __future__ import annotations

import argparse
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
from gridpilot_core.battery import BatteryConfig  # noqa: E402
from gridpilot_forecast.price_impact import residual_load_forecast, within_day_slope  # noqa: E402
from gridpilot_forecast.scenario_impact_lp import (  # noqa: E402
    ABLATION_ARMS, ablation_inputs, daily_impact_slopes, joint_scenarios, lower_tail, scenario_cash, solve_scenario_impact,
)
from run_ml_forecast_sim import CACHE  # noqa: E402
from run_scenario_impact_sim import WINDOWS, load_forecasts  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
FLEETS = (0, 1000, 2000)
PRIMARY = {"window": "W2", "fleet_mw": 1000, "metric": "net_fixed", "comparison": "bias_hourly minus p50_fixed"}
CONTRASTS = (("bias_hourly", "p50_fixed"), ("bias_level", "p50_fixed"), ("slope_recent", "p50_fixed"),
             ("neutral", "p50_fixed"), ("neutral", "bias_hourly"), ("bias_hourly", "bias_level"))
LABELS = {"p50_fixed": "P50, fixed slope", "bias_level": "P50 + level bias, fixed slope",
          "bias_hourly": "P50 + hourly bias, fixed slope", "slope_recent": "P50, recent slope",
          "neutral": "hourly bias + recent slope (v0.28.0 risk-neutral)"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="solve only this many days per window; write nothing")
    args = ap.parse_args()
    t0 = time.time()
    d = pd.read_csv(CACHE, parse_dates=["time_utc"]).set_index("time_utc")
    d.index = d.index.tz_convert("Europe/Berlin")
    prices = d["price"].astype(float)
    slopes = daily_impact_slopes(d)
    forecasts = load_forecasts()
    battery = BatteryConfig()
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    rows, windows, bias_rows = [], {}, []
    rl = residual_load_forecast(d)
    for win, (start, end) in WINDOWS.items():
        pre = d.index < pd.Timestamp(start, tz="Europe/Berlin")
        est = within_day_slope(prices[pre], rl[pre])
        fixed = float(est["slope_eur_mwh_per_mw"])
        days = [x for x in sorted(forecasts) if start <= x <= end]
        if args.limit:
            days = days[:args.limit]
        windows[win] = {"start": start, "end": end, "days": len(days), "fixed_slope": est}
        for i, day in enumerate(days):
            f = forecasts[day]
            actual = prices.reindex(f.index).to_numpy(float)
            if not np.isfinite(actual).all():
                raise ValueError(f"missing actual prices on {day}")
            sc = joint_scenarios(day, forecasts, prices, slopes)
            if sc is None:
                raise ValueError(f"insufficient scenario history on {day}")
            paths, past_slopes, used = sc
            p50 = f.to_numpy(float)
            corr = paths.mean(axis=0) - p50
            bias_rows.append({"window": win, "day": day, "level_correction": float(corr.mean()),
                              "p50_error": float((actual - p50).mean()),
                              "p50_mae": float(np.abs(actual - p50).mean()),
                              "hourly_mae": float(np.abs(actual - p50 - corr).mean()),
                              "level_mae": float(np.abs(actual - p50 - corr.mean()).mean()),
                              "p50_spread": float(p50.max() - p50.min()),
                              "hourly_spread": float((p50 + corr).max() - (p50 + corr).min()),
                              "actual_spread": float(actual.max() - actual.min()),
                              "recent_slope": float(past_slopes.mean()), "fixed_slope": fixed})
            stress = float(slopes.loc[day]) if day in slopes.index else float("nan")
            for n in FLEETS:
                k = fixed * n
                for arm in ABLATION_ARMS:
                    plan_p, plan_slope = ablation_inputs(arm, p50, paths, past_slopes, fixed)
                    sol = solve_scenario_impact(plan_p, plan_slope * n, battery, costs, risk_weight=0)
                    c, dis = sol.charge, sol.discharge
                    energy = battery.initial_soc * battery.energy_mwh + np.cumsum(
                        battery.eta_charge * c - dis / battery.eta_discharge)
                    violation = max(0.0,
                                    battery.soc_min * battery.energy_mwh - float(energy.min()),
                                    float(energy.max()) - battery.soc_max * battery.energy_mwh,
                                    abs(float(energy[-1]) - battery.initial_soc * battery.energy_mwh))
                    rows.append({
                        "window": win, "day": day, "fleet_mw": n, "arm": arm,
                        "net_fixed": float(scenario_cash(c, dis, actual, k, costs)[0]),
                        "net_daily_proxy": float(scenario_cash(c, dis, actual, 0.0 if n == 0 else stress * n, costs)[0]),
                        "throughput_mwh": float((c + dis).sum()),
                        "energy_violation_mwh": violation,
                        "last_scenario_day": used[-1],
                    })
            if args.limit or (i + 1) % 100 == 0:
                print(f"{win} {i+1}/{len(days)} {day} elapsed {time.time()-t0:.1f}s", flush=True)

    daily = pd.DataFrame(rows).sort_values(["window", "day", "fleet_mw", "arm"])
    bias = pd.DataFrame(bias_rows)
    if args.limit:
        print(daily.drop(columns=["last_scenario_day"]).to_string(index=False))
        return 0
    if daily["energy_violation_mwh"].max() > 1e-5:
        raise RuntimeError("infeasible schedule")
    if not (daily["last_scenario_day"] < daily["day"]).all():
        raise RuntimeError("non-causal scenario")

    # reproduction check against the stored v0.28.0 daily results (same arms, same inputs)
    repro = {}
    old_path = OUT / "scenario_impact_sim_daily.csv"
    if old_path.exists():
        old = pd.read_csv(old_path)
        for arm in ("p50_fixed", "neutral"):
            a = daily[daily.arm == arm].set_index(["window", "day", "fleet_mw"]).net_fixed
            b = old[old.arm == arm].set_index(["window", "day", "fleet_mw"]).net_fixed
            j = pd.concat([a, b], axis=1, keys=["new", "old"]).dropna()
            repro[arm] = {"days": int(len(j)), "max_abs_diff_eur": float((j.new - j.old).abs().max())}

    summary, comparisons = [], []
    for (win, n), g in daily.groupby(["window", "fleet_mw"]):
        for arm in ABLATION_ARMS:
            a = g[g.arm == arm]
            summary.append({"window": win, "fleet_mw": int(n), "arm": arm, "days": len(a),
                            "net_fixed_eur": float(a.net_fixed.sum()),
                            "net_daily_proxy_eur": float(a.net_daily_proxy.sum()),
                            "loss_days_fixed": int((a.net_fixed < -1e-8).sum()),
                            "lower_tail10_fixed_eur_day": lower_tail(a.net_fixed, 0.10),
                            "efc": float(a.throughput_mwh.sum() / (2 * battery.energy_mwh))})
        for metric in ("net_fixed", "net_daily_proxy"):
            piv = g.pivot(index="day", columns="arm", values=metric).dropna()
            for x, y in CONTRASTS:
                ci = block_bootstrap_mean_diff_ci(piv[x], piv[y], block=7, n_boot=400, alpha=0.10, seed=0)
                comparisons.append({"window": win, "fleet_mw": int(n), "metric": metric,
                                    "comparison": f"{x} minus {y}", **ci})
    bias_summary = []
    for win, b in bias.groupby("window"):
        bias_summary.append({"window": win, "days": len(b),
                             "mean_level_correction": float(b.level_correction.mean()),
                             "mean_realised_p50_error": float(b.p50_error.mean()),
                             "corr_level_correction_vs_realised_error": float(np.corrcoef(b.level_correction, b.p50_error)[0, 1]),
                             "mae_p50": float(b.p50_mae.mean()), "mae_level_corrected": float(b.level_mae.mean()),
                             "mae_hourly_corrected": float(b.hourly_mae.mean()),
                             "mean_daily_spread_p50": float(b.p50_spread.mean()),
                             "mean_daily_spread_hourly_corrected": float(b.hourly_spread.mean()),
                             "mean_daily_spread_actual": float(b.actual_spread.mean()),
                             "mean_recent_slope": float(b.recent_slope.mean()), "fixed_slope": float(b.fixed_slope.iloc[0])})
    result = {
        "paper_trading_only": True, "version": "0.29.0", "primary": PRIMARY, "windows": windows,
        "arms": {a: LABELS[a] for a in ABLATION_ARMS},
        "lookback_days": 60, "scenarios_per_day": 20, "impact_segments": 4,
        "battery": "1 MW / 2 MWh, charge and discharge efficiency 0.95, SoC 5-95 %, starts and ends each day at 50 %",
        "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": costs.degradation_eur_per_mwh},
        "checks": {"max_energy_violation_mwh": float(daily.energy_violation_mwh.max()), "reproduces_v028": repro},
        "forecast_bias": bias_summary, "summary": summary, "comparisons": comparisons,
        "ci_note": "7-day moving-block bootstrap, 400 draws, 90 %, seed 0",
        "attribution": "Energy-Charts / SMARD - CC BY 4.0",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    daily.to_csv(OUT / "scenario_ablation_sim_daily.csv", index=False, float_format="%.4f")
    (OUT / "scenario_ablation_sim.json").write_text(json.dumps(result, indent=2, default=str) + chr(10))
    write_md(result)
    plot(result)
    print(pd.DataFrame(summary).round(2).to_string(index=False))
    c = pd.DataFrame(comparisons)
    print(c[c.metric == "net_fixed"].round(3).to_string(index=False))
    print(pd.DataFrame(bias_summary).round(3).to_string(index=False))
    print(json.dumps(result["checks"]))
    print(f"done {time.time()-t0:.1f}s")
    return 0


def _ci(c):
    return f"{c['mean_diff']:+.2f} [{c['ci_low']:+.2f}, {c['ci_high']:+.2f}]"


def write_md(r: dict) -> None:
    s = pd.DataFrame(r["summary"])
    c = pd.DataFrame(r["comparisons"])
    prim = c[(c.window == "W2") & (c.fleet_mw == 1000) & (c.metric == "net_fixed") & (c.comparison == PRIMARY["comparison"])].iloc[0]
    lines = ["# Risk-neutral scenario LP ablation (v0.29.0)", "",
             "**Paper trading only.** No orders, no exchange connectivity. Simulated historical results, not real-money performance.", "",
             "## Question", "",
             "The v0.28.0 risk-neutral scenario LP beat the P50 impact-aware baseline. It changed two planning inputs at once:",
             "a causal forecast-bias correction (mean past error of the ex-ante ML P50 by Berlin clock hour over 20 of the previous 60 days)",
             "and a recent impact slope (mean of those days' daily **PROXY** slopes). Which one carries the gain?", "",
             "| Arm | Price path | Impact slope |", "|---|---|---|",
             "| p50_fixed | P50 | fixed pre-window |", "| bias_level | P50 + mean past error (one number per day) | fixed |",
             "| bias_hourly | P50 + mean past error by clock hour | fixed |", "| slope_recent | P50 | mean recent daily slope |",
             "| neutral | P50 + hourly error | recent (= v0.28.0 risk-neutral arm) |", "",
             "Data, battery (1 MW / 2 MWh, day-cyclic at 50 % SoC), costs (ECC clearing 0.015 EUR/MWh, **ASSUMED** wear 5 EUR/MWh), windows",
             "and settlement are unchanged from [SCENARIO_IMPACT_SIM.md](SCENARIO_IMPACT_SIM.md). All arms are deterministic LPs.", "",
             "## Pre-declared primary result", "",
             f"W2 (2024-11-01 to 2025-10-30), 1,000 MW, fixed-impact settlement, bias_hourly - p50_fixed: **{_ci(prim)} EUR/day** (90 % CI).", "",
             "## Net value per 1 MW unit (EUR, fixed-impact settlement)", "",
             "| Window | Fleet MW | " + " | ".join(ABLATION_ARMS) + " |", "|---|---:|" + "---:|" * len(ABLATION_ARMS)]
    for (win, n), g in s.groupby(["window", "fleet_mw"]):
        v = g.set_index("arm").net_fixed_eur
        lines.append(f"| {win} | {n:,} | " + " | ".join(f"{v[a]:,.0f}" for a in ABLATION_ARMS) + " |")
    lines += ["", "## Differences (EUR/day, 90 % CI, fixed-impact settlement)", "",
              "| Window | Fleet MW | " + " | ".join(f"{x} - {y}" for x, y in CONTRASTS) + " |", "|---|---:|" + "---:|" * len(CONTRASTS)]
    cf = c[c.metric == "net_fixed"]
    for (win, n), g in cf.groupby(["window", "fleet_mw"]):
        v = g.set_index("comparison")
        lines.append(f"| {win} | {n:,} | " + " | ".join(_ci(v.loc[f'{x} minus {y}']) for x, y in CONTRASTS) + " |")
    lines += ["", "## Forecast bias", "", "| Window | Days | Mean level correction EUR/MWh | Mean realised P50 error | Corr(correction, error) | MAE P50 | MAE level-corrected | MAE hourly-corrected | Daily spread P50 / hourly-corrected / actual | Recent slope | Fixed slope |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|"]
    for b in r["forecast_bias"]:
        lines.append(f"| {b['window']} | {b['days']} | {b['mean_level_correction']:+.2f} | {b['mean_realised_p50_error']:+.2f} | {b['corr_level_correction_vs_realised_error']:.3f} | "
                     f"{b['mae_p50']:.2f} | {b['mae_level_corrected']:.2f} | {b['mae_hourly_corrected']:.2f} | "
                     f"{b['mean_daily_spread_p50']:.1f} / {b['mean_daily_spread_hourly_corrected']:.1f} / {b['mean_daily_spread_actual']:.1f} | "
                     f"{1000 * b['mean_recent_slope']:.2f} | {1000 * b['fixed_slope']:.2f} |")
    lines += ["", "Prices, errors and spreads in EUR/MWh; spread = daily max minus min. Slopes in EUR/MWh per GW.", "",
              "## Checks", "", f"- Max energy violation {r['checks']['max_energy_violation_mwh']:.2e} MWh.",
              f"- Reproduction of v0.28.0 daily net values: {json.dumps(r['checks']['reproduces_v028'])}.", "",
              "Data: Energy-Charts / SMARD, DE-LU, CC BY 4.0. Impact slopes are a PROXY (within-day regression of price on the TSO residual-load forecast)."]
    (OUT / "SCENARIO_ABLATION_SIM.md").write_text(chr(10).join(lines) + chr(10))


def plot(result: dict) -> None:
    c = pd.DataFrame(result["comparisons"])
    c = c[c.metric == "net_fixed"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharey=True)
    for j, win in enumerate(WINDOWS):
        ax = axes[j]
        for i, (x, y) in enumerate(CONTRASTS[:5]):
            g = c[(c.window == win) & (c.comparison == f"{x} minus {y}")].sort_values("fleet_mw")
            xs = np.arange(len(g)) + (i - 2) * 0.15
            ax.errorbar(xs, g.mean_diff, yerr=[g.mean_diff - g.ci_low, g.ci_high - g.mean_diff], fmt="o", capsize=3, label=f"{x} - {y}")
        ax.axhline(0, color="k", lw=0.8)
        ax.set_xticks(range(3), [f"{n:,} MW" for n in FLEETS])
        ax.set_title(f"{win}: {result['windows'][win]['start']} to {result['windows'][win]['end']}")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("EUR/day per 1 MW unit (90 % CI)")
    axes[0].legend(fontsize=7)
    fig.suptitle("GridPilot v0.29.0 - which input of the risk-neutral scenario LP helps? (paper trading only; impact = PROXY)")
    fig.text(0.01, 0.005, "Data: Energy-Charts / SMARD - CC BY 4.0", fontsize=8)
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    fig.savefig(OUT / "scenario_ablation_sim.png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    raise SystemExit(main())

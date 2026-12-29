#!/usr/bin/env python3
"""Joint price-and-impact scenario LP backtest (v0.28.0). Paper trading only.

Pre-declared primary comparison: window 2024-11-01 to 2025-10-30, fleet 1,000 MW,
joint CVaR minus P50 impact-aware, settled at the fixed pre-window impact slope.

    python packages/simulator/scripts/run_scenario_impact_sim.py
    python packages/simulator/scripts/run_scenario_impact_sim.py --limit 3   # smoke run, no files written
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
    daily_impact_slopes, joint_scenarios, lower_tail, scenario_cash, solve_scenario_impact,
)
from run_fan_calibration_sim import _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
DUMPS = ROOT / "packages" / "simulator" / "results" / "dumps"
WINDOWS = {
    "W2": ("2024-11-01", "2025-10-30"),
    "W3": ("2025-11-01", "2026-10-30"),
}
FLEETS = (0, 1000, 2000)
ARMS = ("p50_fixed", "neutral", "cvar_price", "cvar_joint")
RISK_WEIGHT = 0.5
ALPHA = 0.10

def load_forecasts() -> dict[str, pd.Series]:
    out = {}
    for name in ("ml_lag1res_raw_fans_w1.json", "ml_lag1res_raw_fans_prev.json", "ml_lag1res_raw_fans.json"):
        fans = _fans_from_summary(json.loads((DUMPS / name).read_text()))
        for day, f in fans.items():
            if len(f):
                out[day] = f["p50"].astype(float)
    return out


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
    rows = []
    windows = {}

    for win, (start, end) in WINDOWS.items():
        pre = d.index < pd.Timestamp(start, tz="Europe/Berlin")
        rl = residual_load_forecast(d)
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
            stress = float(slopes.loc[day]) if day in slopes.index else float("nan")
            for n in FLEETS:
                k = fixed * n
                ks = past_slopes * n
                for arm in ARMS:
                    if n == 0 and arm == "cvar_joint":
                        continue
                    if arm == "p50_fixed":
                        sol = solve_scenario_impact(f.to_numpy(float), k, battery, costs, risk_weight=0)
                    elif arm == "neutral":
                        sol = solve_scenario_impact(paths.mean(axis=0), float(ks.mean()), battery, costs, risk_weight=0)
                    elif arm == "cvar_price":
                        sol = solve_scenario_impact(paths, float(ks.mean()), battery, costs,
                                                    risk_weight=RISK_WEIGHT, alpha=ALPHA)
                    else:
                        sol = solve_scenario_impact(paths, ks, battery, costs,
                                                    risk_weight=RISK_WEIGHT, alpha=ALPHA)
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
                        "impact_cost_fixed": float(k * ((c - dis) ** 2).sum()),
                        "throughput_mwh": float((c + dis).sum()),
                        "simultaneous_hours": int(((c > 1e-6) & (dis > 1e-6)).sum()),
                        "energy_violation_mwh": violation,
                        "last_scenario_day": used[-1],
                    })
            if args.limit or (i + 1) % 50 == 0:
                print(f"{win} {i+1}/{len(days)} {day} elapsed {time.time()-t0:.1f}s", flush=True)

    daily = pd.DataFrame(rows)
    # With zero impact the joint and price-only CVaR problems are identical.
    zero = daily[(daily.fleet_mw == 0) & (daily.arm == "cvar_price")].copy()
    zero["arm"] = "cvar_joint"
    daily = pd.concat([daily, zero], ignore_index=True).sort_values(["window", "day", "fleet_mw", "arm"])
    if args.limit:
        print(daily.drop(columns=["last_scenario_day"]).to_string(index=False))
        return 0
    if daily["energy_violation_mwh"].max() > 1e-5:
        raise RuntimeError("infeasible schedule")
    if not (daily["last_scenario_day"] < daily["day"]).all():
        raise RuntimeError("non-causal scenario")

    summary = []
    comparisons = []
    for (win, n), g in daily.groupby(["window", "fleet_mw"]):
        for arm in ARMS:
            a = g[g.arm == arm]
            summary.append({
                "window": win, "fleet_mw": int(n), "arm": arm, "days": len(a),
                "net_fixed_eur": float(a.net_fixed.sum()),
                "net_daily_proxy_eur": float(a.net_daily_proxy.sum()),
                "loss_days_fixed": int((a.net_fixed < -1e-8).sum()),
                "lower_tail10_fixed_eur_day": lower_tail(a.net_fixed, 0.10),
                "lower_tail10_daily_proxy_eur_day": lower_tail(a.net_daily_proxy.dropna(), 0.10),
                "worst_day_fixed_eur": float(a.net_fixed.min()),
                "efc": float(a.throughput_mwh.sum() / (2 * battery.energy_mwh)),
                "impact_cost_fixed_eur": float(a.impact_cost_fixed.sum()),
                "idle_days": int((a.throughput_mwh < 1e-6).sum()),
            })
        for metric in ("net_fixed", "net_daily_proxy"):
            piv = g.pivot(index="day", columns="arm", values=metric).dropna()
            ci = block_bootstrap_mean_diff_ci(piv["neutral"], piv["p50_fixed"], block=7, n_boot=400, alpha=0.10, seed=0)
            comparisons.append({"window": win, "fleet_mw": int(n), "metric": metric,
                                "comparison": "neutral minus p50_fixed", **ci})
            for base in ("p50_fixed", "neutral", "cvar_price"):
                ci = block_bootstrap_mean_diff_ci(piv["cvar_joint"], piv[base], block=7, n_boot=400, alpha=0.10, seed=0)
                comparisons.append({"window": win, "fleet_mw": int(n), "metric": metric,
                                    "comparison": f"cvar_joint minus {base}", **ci})
    result = {
        "paper_trading_only": True,
        "version": "0.28.0",
        "primary": {"window": "W2", "fleet_mw": 1000, "metric": "net_fixed",
                    "comparison": "cvar_joint minus p50_fixed"},
        "windows": windows,
        "risk_weight": RISK_WEIGHT, "alpha": ALPHA, "lookback_days": 60, "scenarios_per_day": 20,
        "impact_segments": 4,
        "battery": "1 MW / 2 MWh, charge and discharge efficiency 0.95, SoC 5-95 %, starts and ends each day at 50 %",
        "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": costs.degradation_eur_per_mwh},
        "checks": {
            "max_energy_violation_mwh": float(daily.energy_violation_mwh.max()),
            "simultaneous_hours": int(daily.simultaneous_hours.sum()),
            "days_missing_daily_slope": int(daily.loc[daily.net_daily_proxy.isna(), ["window", "day"]].drop_duplicates().shape[0]),
        },
        "summary": summary, "comparisons": comparisons,
        "ci_note": "7-day moving-block bootstrap, 400 draws, 90 %, seed 0",
        "attribution": "Energy-Charts / SMARD - CC BY 4.0",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    daily.to_csv(OUT / "scenario_impact_sim_daily.csv", index=False, float_format="%.4f")
    (OUT / "scenario_impact_sim.json").write_text(json.dumps(result, indent=2, default=str) + chr(10))
    plot(result)
    print(pd.DataFrame(summary).round(2).to_string(index=False))
    print(json.dumps(result["checks"]))
    print(f"done {time.time()-t0:.1f}s")
    return 0


def plot(result: dict) -> None:
    s = pd.DataFrame(result["summary"])
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharex="col")
    labels = {"p50_fixed": "P50, fixed impact", "neutral": "Risk-neutral scenarios",
              "cvar_price": "CVaR, price scenarios", "cvar_joint": "CVaR, joint price + impact"}
    for j, win in enumerate(WINDOWS):
        for arm in ARMS:
            a = s[(s.window == win) & (s.arm == arm)].sort_values("fleet_mw")
            axes[0, j].plot(a.fleet_mw, a.net_fixed_eur / 1000, marker="o", label=labels[arm])
            axes[1, j].plot(a.fleet_mw, a.lower_tail10_fixed_eur_day, marker="o", label=labels[arm])
        info = result["windows"][win]
        axes[0, j].set_title(f"{win}: {info['start']} to {info['end']}")
        axes[1, j].set_xlabel("Fleet bidding as one portfolio (MW)")
        for ax in axes[:, j]:
            ax.grid(alpha=0.3)
    axes[0, 0].set_ylabel("Net EUR per 1 MW unit, thousands")
    axes[1, 0].set_ylabel("Mean of worst 10 % of days (EUR/day)")
    axes[0, 0].legend(fontsize=8)
    fig.suptitle("GridPilot v0.28.0 - joint scenario LP (paper trading only; impact = PROXY)")
    fig.text(0.01, 0.005, "Data: Energy-Charts / SMARD - CC BY 4.0", fontsize=8)
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    fig.savefig(OUT / "scenario_impact_sim.png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    raise SystemExit(main())

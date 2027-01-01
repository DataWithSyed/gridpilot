#!/usr/bin/env python3
"""Opt-in causal forecast correction inside the main paper simulator (v0.30.0).

Pre-declared before the run:
  PRIMARY   W1 (2023-11-01 -> 2024-10-30, not part of the v0.28.0/v0.29.0 evaluation), price taker:
            lock with hourly correction minus uncorrected lock; 7-day moving-block bootstrap 95 % CI.
  secondary same contrast on W2, W3 and pooled; Exclusive Links ext13 corrected minus uncorrected;
            shape-only and level-only corrections on the lock.
W2 and W3 warm-start the correction with the preceding window's stored out-of-sample forecasts.
W1 starts without earlier forecasts and uses the original forecast until 10 days are scored.

    python packages/simulator/scripts/run_forecast_correction_sim.py
Paper trading only: no orders, no exchange connectivity.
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
from gridpilot_forecast.exclusive_links import resolve_candidates  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.multiyear import check_windows_disjoint, stratified_block_bootstrap_ci  # noqa: E402
from gridpilot_simulator.scenarios import load_historical_window, load_scenario  # noqa: E402
from run_fan_calibration_sim import _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, WARMUP  # noqa: E402
from run_price_impact_sim import _daily  # noqa: E402
from run_xlinks_scenario_drop_sim import WINDOWS  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
ARMS = {
    "lock": ("cost_aware", "none"),
    "lock_hourly": ("cost_aware", "hourly"),
    "lock_shape": ("cost_aware", "shape"),
    "lock_level": ("cost_aware", "level"),
    "ext13": ("exclusive_links", "none"),
    "ext13_hourly": ("exclusive_links", "hourly"),
}
CONTRASTS = {
    "lock_hourly_minus_lock": ("lock_hourly", "lock"),
    "lock_shape_minus_lock": ("lock_shape", "lock"),
    "lock_level_minus_lock": ("lock_level", "lock"),
    "ext13_hourly_minus_ext13": ("ext13_hourly", "ext13"),
}


def forecast_stats(s: dict, prices: pd.Series) -> dict:
    errs, spreads, actual_spreads, hourly = [], [], [], {h: [] for h in range(24)}
    p = prices.copy()
    p.index = p.index.tz_convert("UTC")
    for f in s["forecasts"].values():
        idx = pd.to_datetime(f["index"], utc=True)
        v = pd.Series(f["p50"], index=idx, dtype=float)
        a = p.reindex(idx)
        ok = v.notna() & a.notna()
        if not ok.any():
            continue
        v, a = v[ok], a[ok]
        e = v - a
        errs.extend(np.abs(e.to_numpy()).tolist())
        spreads.append(float(v.max() - v.min()))
        actual_spreads.append(float(a.max() - a.min()))
        for h, x in zip(v.index.tz_convert("Europe/Berlin").hour, (-e).to_numpy()):
            hourly[int(h)].append(float(x))
    return {"mae": float(np.mean(errs)), "mean_daily_spread": float(np.mean(spreads)),
            "actual_mean_daily_spread": float(np.mean(actual_spreads)),
            "hourly_actual_minus_forecast": [float(np.mean(hourly[h])) if hourly[h] else None for h in range(24)]}


def write_markdown(res: dict) -> None:
    lines = [
        "# Forecast correction in the main simulator (v0.30.0)", "",
        "Paper trading only; historical simulation, not real-money performance.", "",
        "Data: Energy-Charts / SMARD DE-LU day-ahead prices, CC BY 4.0. ML fans: lag1-res, as in v0.13.0 onward.",
        f"Costs per MWh of throughput: {res['costs']['fee_eur_per_mwh']:.3f} EUR ECC clearing fee (lower bound; "
        "see packages/backtest/src/gridpilot_backtest/fees.py), "
        f"{res['costs']['slippage_eur_per_mwh']:.2f} EUR slippage and {res['costs']['degradation_eur_per_mwh']:.2f} EUR "
        "ASSUMED wear. The battery carries its state of charge across days.", "",
        "## Net value (EUR)", "",
        "| window | " + " | ".join(ARMS) + " |",
        "|---|" + "---:|" * len(ARMS),
    ]
    for w in res["windows"]:
        vals = {r["arm"]: r["net_eur"] for r in res["arms"] if r["window"] == w}
        lines.append(f"| {w} | " + " | ".join(f"{vals[a]:,.0f}" for a in ARMS) + " |")
    lines += ["", "## Paired differences, EUR/day [95 % CI]", "",
              "| window | " + " | ".join(CONTRASTS) + " |", "|---|" + "---:|" * len(CONTRASTS)]
    for w in list(res["windows"]) + ["pooled"]:
        src = res["pooled_ci"] if w == "pooled" else res["ci"][w]
        cells = []
        for c in CONTRASTS:
            x = src[c]
            cells.append(_fmt_ci(x))
        lines.append(f"| {w} | " + " | ".join(cells) + " |")
    lines += ["", "## Forecast diagnostics (lock arms)", "",
              "| window | arm | MAE EUR/MWh | mean daily spread | actual mean daily spread | corrected days |",
              "|---|---|---:|---:|---:|---:|"]
    for r in res["arms"]:
        if "forecast" in r:
            f = r["forecast"]
            lines.append(f"| {r['window']} | {r['arm']} | {f['mae']:.2f} | {f['mean_daily_spread']:.2f} | "
                         f"{f['actual_mean_daily_spread']:.2f} | {r['corrected_days']} |")
    lines += ["", "W1 cold-starts the correction; W2 and W3 use the previous window's forecasts as warm-up.",
              "7-day moving-block bootstrap, 1,000 draws, seed 0; pooled intervals resample within each window.",
              "", "![cumulative differences](forecast_correction_sim.png)", ""]
    (OUT / "FORECAST_CORRECTION_SIM.md").write_text("\n".join(lines), encoding="utf-8")


def _fmt_ci(x: dict) -> str:
    m = x.get("mean_diff", x.get("mean"))
    lo = x.get("ci_low", x.get("low", x.get("lo")))
    hi = x.get("ci_high", x.get("high", x.get("hi")))
    if m is None or lo is None or hi is None:
        raise KeyError(f"unexpected bootstrap result: {x}")
    return f"{m:+.2f} [{lo:+.2f}, {hi:+.2f}]"


def main() -> int:
    t0 = time.time()
    for d, _, _ in WINDOWS.values():
        if not Path(d).exists():
            print(f"missing {d}: ML fan dump", file=sys.stderr)
            return 2
    check_windows_disjoint({w: (s, e) for w, (_, s, e) in WINDOWS.items()})
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    rows, daily = [], {}
    previous = None
    for w, (dump, start, end) in WINDOWS.items():
        fans = _fans_from_summary(json.loads(Path(dump).read_text()))
        scen = load_scenario("historical", cache=CACHE, start=start, end=end, warmup_days=WARMUP)
        history = None
        if previous is not None:
            a = (pd.Timestamp(min(fans)) - pd.Timedelta(days=60)).strftime("%Y-%m-%d")
            prev_days = sorted(d for d in previous if a <= d < min(fans))
            pp = load_historical_window(CACHE, a, start + " 23:00")
            pp.index = pp.index.tz_convert("UTC")
            history = {}
            for d in prev_days:
                f = previous[d]["p50"].copy()
                f.index = f.index.tz_convert("UTC")
                history[d] = pd.DataFrame({"p50": f, "actual": pp.reindex(f.index)})
        for arm, (policy, mode) in ARMS.items():
            kw = {} if policy == "cost_aware" else {
                "xlinks_candidates": resolve_candidates("ext13"), "spread_margin_mult": 1.0}
            cfg = SimConfig(costs=costs, policy=policy, project_soc=True, forecast="precomputed",
                            info_set="published", precomputed_fans=fans, forecast_correction=mode,
                            forecast_correction_history=history if mode != "none" else None, **kw)
            s = run_simulation(scen, cfg)
            dn = _daily(s, costs)
            dn.index = pd.to_datetime(dn.index)
            daily[(w, arm)] = dn
            log = (s.get("forecast_correction") or {}).get("log") or []
            for e in log:
                if e["last_scored_day"] is not None and e["last_scored_day"] >= e["delivery_day"]:
                    raise RuntimeError(f"lookahead in correction log: {e}")
            r = {"window": w, "arm": arm, "net_eur": float(s["pnl"]["ml_net_eur"]),
                 "net_loss_days": int((dn < -1e-9).sum()),
                 "throughput_mwh": float(s["actions"]["grid_in_mwh"].sum() + s["actions"]["grid_out_mwh"].sum()),
                 "corrected_days": int(sum(e["applied"] for e in log)), "days": len(dn)}
            if policy == "cost_aware":
                r["forecast"] = forecast_stats(s, scen.prices)
            rows.append(r)
            print(f"{w} {arm:14s} net {r['net_eur']:10.2f} corrected {r['corrected_days']:3d} "
                  f"{time.time() - t0:.0f}s", flush=True)
            del s
            gc.collect()
        previous = fans

    ci = {w: {c: block_bootstrap_mean_diff_ci(daily[(w, a)], daily[(w, b)], block=7, n_boot=1000,
                                              alpha=0.05, seed=0)
              for c, (a, b) in CONTRASTS.items()} for w in WINDOWS}
    pooled = {c: stratified_block_bootstrap_ci({w: daily[(w, a)] - daily[(w, b)] for w in WINDOWS},
                                               block=7, n_boot=1000, seed=0)
              for c, (a, b) in CONTRASTS.items()}
    res = {"paper_trading_only": True, "no_real_orders": True,
           "windows": {w: [s, e] for w, (_, s, e) in WINDOWS.items()},
           "primary": "w1_2023_24: lock_hourly minus lock",
           "arms": rows, "ci": ci, "pooled_ci": pooled,
           "costs": {k: getattr(costs, k) for k in
                     ("fee_eur_per_mwh", "slippage_eur_per_mwh", "degradation_eur_per_mwh")},
           "attribution": "Energy-Charts / SMARD - CC BY 4.0", "runtime_s": round(time.time() - t0)}
    (OUT / "forecast_correction_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    frame = pd.concat({f"{w}|{a}": v for (w, a), v in daily.items()}, axis=1)
    frame.to_csv(OUT / "forecast_correction_sim_daily_net.csv", float_format="%.4f")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    for c in ("lock_hourly_minus_lock", "lock_shape_minus_lock", "ext13_hourly_minus_ext13"):
        a, b = CONTRASTS[c]
        ys, offset = [], 0
        for w in WINDOWS:
            diff = (daily[(w, a)] - daily[(w, b)]).to_numpy()
            ys.extend((np.cumsum(diff) + offset).tolist())
            offset = ys[-1]
        axes[0].plot(np.arange(1, len(ys) + 1), ys, label=c.replace("_minus_", " − ").replace("_", " "))
    off = 0
    for w in list(WINDOWS)[:-1]:
        off += len(daily[(w, "lock")])
        axes[0].axvline(off, color="grey", ls=":", lw=1)
    axes[0].axhline(0, color="black", lw=.7)
    axes[0].set_xlabel("simulated day, W1 → W2 → W3")
    axes[0].set_ylabel("cumulative net difference, EUR")
    axes[0].set_title("Correction minus uncorrected policy")
    axes[0].legend(fontsize=8)
    for arm, label in (("lock", "original P50"), ("lock_hourly", "hourly correction")):
        hs = [r["forecast"]["hourly_actual_minus_forecast"] for r in rows if r["arm"] == arm]
        axes[1].plot(range(24), np.nanmean(np.array(hs, float), axis=0), marker="o", ms=3, label=label)
    axes[1].axhline(0, color="black", lw=.7)
    axes[1].set_xlabel("hour, Europe/Berlin")
    axes[1].set_ylabel("actual − forecast, EUR/MWh")
    axes[1].set_title("Mean forecast error by hour, three windows")
    axes[1].legend(fontsize=8)
    fig.suptitle("GridPilot paper simulation — Energy-Charts / SMARD, CC BY 4.0")
    fig.tight_layout()
    fig.savefig(OUT / "forecast_correction_sim.png", dpi=130)
    plt.close(fig)
    print(json.dumps({"sample_ci": ci[next(iter(WINDOWS))], "pooled": pooled}, indent=1, default=str))
    write_markdown(res)
    print(f"done {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

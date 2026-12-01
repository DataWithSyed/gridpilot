#!/usr/bin/env python3
"""Fan calibration vs paper P&L on the strictly ex-ante ML gate-closure path (v0.14.0; paper only, no orders).

Plan item 3: the ML fan under-covers (P10-P90 ~0.72 vs nominal 0.80). Does fixing coverage pay?

1. One ML run with the v0.13.0 strictly ex-ante vintage (``lag1-res``) and the cost-aware lock; must
   reproduce 74,295 € net. Its raw daily fans are stored (gitignored dump) and replayed for every other
   arm with ``forecast="precomputed"`` (the ML fan depends only on public history, so the replay is exact).
2. Causal online quantile-tracking calibration (``gridpilot_forecast.fan_calibration``, one update per
   delivery day against the applied band) at lr 24 / 48 (pre-declared) / 120 €/MWh per scored day, against no calibration, for the three policies:
   cost_aware (P50 only - control, must be identical), quantile_bids and water_value_bids (read P10/P90).

Same window, costs and warm-up as run_fundamentals_vintage_sim.py.

    python packages/simulator/scripts/run_fan_calibration_sim.py      # ~1 ML run + 10 replays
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
from gridpilot_forecast.fan_calibration import fan_scores  # noqa: E402
from gridpilot_forecast.gate_forecast import fundamentals_from_cache, lag_fundamentals  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
DUMP = ROOT / "packages" / "simulator" / "results" / "dumps" / "ml_lag1res_raw_fans.json"
V013_LAG1RES_NET = 74_295.0  # benchmarks/fund_vintage_sim.json, arm lag1-res (rounded)
PRE_DECLARED_LR = 48.0
LRS = (24.0, 48.0, 120.0)  # EUR/MWh per scored day (= 1 / 2 / 5 per hour x 24)
POLS = ("cost_aware", "quantile_bids", "water_value_bids")


def _fans_from_summary(d: dict) -> dict[str, pd.DataFrame]:
    out = {}
    for day, f in d.items():
        idx = pd.DatetimeIndex(pd.to_datetime(f["index"], utc=True)).tz_convert("Europe/Berlin")
        out[day] = pd.DataFrame({k: f[k] for k in ("p10", "p50", "p90")}, index=idx, dtype=float)
    return out


def _daily_cash(s: dict, costs) -> tuple[pd.Series, float, float]:
    act = s["actions"]
    gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
    px = act["price"].fillna(0.0).to_numpy()
    thr = gin + gout
    cash = px * (gout - gin) - costs.fee_eur_per_mwh * thr
    day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date.to_numpy()
    return pd.Series(cash, index=day).groupby(level=0).sum(), float(cash.sum()), float(thr.sum() / (2 * 2.0))


def main() -> int:
    t0 = time.time()
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    prices = scen.prices.copy()
    prices.index = pd.DatetimeIndex([pd.Timestamp(t).tz_convert("Europe/Berlin") for t in prices.index])
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    rows, daily = {}, {}

    if DUMP.exists():
        fans = _fans_from_summary(json.loads(DUMP.read_text()))
        ml_ref = json.loads(DUMP.with_suffix(".meta.json").read_text())
    else:
        fund = lag_fundamentals(fundamentals_from_cache(CACHE), "lag1-res")
        cfg = SimConfig(costs=costs, policy="cost_aware", project_soc=True, forecast="ml",
                        info_set="published", fundamentals=fund)
        s = run_simulation(scen, cfg)
        DUMP.parent.mkdir(parents=True, exist_ok=True)
        DUMP.write_text(json.dumps(s["forecasts"]))
        d, mc, efc = _daily_cash(s, costs)
        ml_ref = {"net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]), "market_cash_net_fee_eur": mc, "efc": efc}
        DUMP.with_suffix(".meta.json").write_text(json.dumps(ml_ref))
        fans = _fans_from_summary(s["forecasts"])
        del s
        gc.collect()
    print(f"ML lag1-res reference net {ml_ref['net_after_wear_and_fee_eur']:.0f}  {time.time() - t0:.0f}s", flush=True)

    arms = [(p, "none", 0.0) for p in POLS] + [(p, "quantile_tracking", lr) for p in POLS for lr in LRS]
    for pol, cal, lr in arms:
        name = f"{pol}|{'raw' if cal == 'none' else f'qt{lr:g}'}"
        cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                        precomputed_fans=fans, fan_calibration=cal, fan_calibration_lr=lr or PRE_DECLARED_LR)
        s = run_simulation(scen, cfg)
        d, mc, efc = _daily_cash(s, costs)
        daily[name] = d
        r = {"policy": pol, "calibration": cal, "lr": lr if cal != "none" else None,
             "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]), "market_cash_net_fee_eur": mc, "efc": efc,
             "pf_oracle_net_eur": float(s["pnl"]["perfect_foresight_net_eur"]), "killed": bool(s["risk"]["killed"]),
             **fan_scores(_fans_from_summary(s["forecasts"]), prices)}
        if s.get("fan_calibration"):
            fc = s["fan_calibration"]
            r.update({"final_m_lo": fc["final_m_lo"], "final_m_hi": fc["final_m_hi"], "n_scored_hours": fc["n_updates"]})
        r["capture_vs_pf_net_pct"] = 100 * r["net_after_wear_and_fee_eur"] / r["pf_oracle_net_eur"]
        rows[name] = r
        print(f"{name:26s} net {r['net_after_wear_and_fee_eur']:9.0f} EFC {r['efc']:6.1f} cov {r['coverage_p10_p90']:.3f} "
              f"width {r['mean_width_eur_mwh']:.1f}  {time.time() - t0:.0f}s", flush=True)
        del s
        gc.collect()

    ci = {}
    for pol in POLS:
        for lr in LRS:
            a, b = f"{pol}|qt{lr:g}", f"{pol}|raw"
            ci[f"{a} minus {b}"] = block_bootstrap_mean_diff_ci(daily[a], daily[b], block=7, n_boot=400, alpha=0.10, seed=0)
    for pol in ("quantile_bids", "water_value_bids"):
        a, b = f"{pol}|qt{PRE_DECLARED_LR:g}", "cost_aware|raw"
        ci[f"{a} minus {b}"] = block_bootstrap_mean_diff_ci(daily[a], daily[b], block=7, n_boot=400, alpha=0.10, seed=0)

    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published", "fundamentals_vintage": "lag1-res",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "calibration": {"method": "online conformal quantile tracking per tail (Angelopoulos, Candes & Tibshirani, NeurIPS 2023)",
                           "alpha_per_tail": 0.10, "pre_declared_lr": PRE_DECLARED_LR, "lr_grid": list(LRS),
                           "update": "once per delivery day, with the miss share of the band actually applied, when that day is public at a later gate; P50 unchanged",
                           "lr_unit": "EUR/MWh per scored day"},
           "ml_reference": ml_ref, "v013_lag1res_net_eur": V013_LAG1RES_NET,
           "arms": rows, "daily_cash_ci": ci, "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    (OUT / "fan_calibration_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for pol, mk in zip(POLS, "osd"):
        xs = [rows[f"{pol}|raw"]["coverage_p10_p90"]] + [rows[f"{pol}|qt{lr:g}"]["coverage_p10_p90"] for lr in LRS]
        ys = [rows[f"{pol}|raw"]["net_after_wear_and_fee_eur"] / 1e3] + [rows[f"{pol}|qt{lr:g}"]["net_after_wear_and_fee_eur"] / 1e3 for lr in LRS]
        axes[0].plot(xs, ys, marker=mk, label=pol)
        axes[0].annotate("raw", (xs[0], ys[0]), fontsize=7)
    axes[0].axvline(0.8, color="k", lw=0.8, ls="--")
    axes[0].set_xlabel("Realised P10-P90 coverage"); axes[0].set_ylabel("Net after wear + fee (k€)")
    axes[0].set_title("Coverage vs paper P&L (raw, lr 24/48/120)"); axes[0].legend(fontsize=8); axes[0].grid(alpha=0.3)
    # margin path of the pre-declared arm (re-run cheaply from the stored fans)
    from gridpilot_forecast.fan_calibration import OnlineFanCalibrator
    cal = OnlineFanCalibrator(lr=PRE_DECLARED_LR)
    for d0 in sorted(fans):  # same causal order as the simulator (each day scored once public)
        cal.update(fans[d0], prices, day=d0)
    path = pd.DataFrame(cal.history)
    axes[1].plot(pd.to_datetime(path["day"]), path["m_hi"], label="m_hi (added to P90)")
    axes[1].plot(pd.to_datetime(path["day"]), path["m_lo"], label="m_lo (subtracted from P10)")
    axes[1].axhline(0, color="k", lw=0.8); axes[1].set_ylabel("€/MWh"); axes[1].legend(fontsize=8)
    axes[1].set_title(f"Tail margins, lr {PRE_DECLARED_LR:g}"); axes[1].grid(alpha=0.3)
    fig.suptitle("ML lag1-res fan calibration, DE-LU 2025-11-01 → 2026-10-30 (paper only)", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "fan_calibration_sim.png", dpi=130)

    lines = ["# Fan calibration vs paper P&L on the ex-ante ML gate-closure path (paper only)", "",
             f"Window {START} → {END}, {WARMUP} warm-up days, published D-1 info set, ML fan with lag1-res fundamentals "
             "(strictly ex-ante, v0.13.0), replayed for every arm; fee 0.015 €/MWh (sourced), wear 5 €/MWh (ASSUMED), 1 MW / 2 MWh.",
             f"ML reference run: {ml_ref['net_after_wear_and_fee_eur']:,.0f} € net (v0.13.0 published {V013_LAG1RES_NET:,.0f}).", "",
             "| Arm | Net after wear + fee (€) | % of PF | EFC | Coverage | Below P10 | Above P90 | Width (€/MWh) | Pinball P10 | Pinball P90 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in rows.items():
        lines.append(f"| `{name}` | {r['net_after_wear_and_fee_eur']:,.0f} | {r['capture_vs_pf_net_pct']:.1f} % | {r['efc']:.1f} | "
                     f"{r['coverage_p10_p90']:.3f} | {r['miss_below_p10']:.3f} | {r['miss_above_p90']:.3f} | "
                     f"{r['mean_width_eur_mwh']:.1f} | {r['pinball_p10']:.2f} | {r['pinball_p90']:.2f} |")
    lines += ["", "Daily market-cash differences (7-day block bootstrap, 400 draws, 90 % CI):"]
    lines += [f"- {k}: {c['mean_diff']:+.2f} €/day [{c['ci_low']:.2f}, {c['ci_high']:.2f}]" for k, c in ci.items()]
    lines += ["", "![calibration](fan_calibration_sim.png)", "", "Paper trading only. No exchange connectivity, no orders."]
    (OUT / "FAN_CALIBRATION_SIM.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

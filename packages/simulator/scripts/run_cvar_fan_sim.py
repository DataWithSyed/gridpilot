#!/usr/bin/env python3
"""Integrated CVaR + cost-aware dispatch on the strictly ex-ante ML fan (v0.15.0; paper only, no orders).

Plan item 2. The v0.6 CVaR policy builds its scenarios from the last 60 realised days mapped onto
today's hours (price climatology): it ignores the forecast. Here the scenario set is anchored on the
ML gate-closure P50 and spread by the forecaster's own errors on the last 60 public delivery days
(``gridpilot_forecast.cvar_lp.fan_residual_scenarios``), then solved with the same cost-aware
Rockafellar-Uryasev CVaR LP (sourced fee, wear 5 EUR/MWh ASSUMED, alpha 5 %).

Arms (all replay the stored v0.13.0 lag1-res ML fans, ``forecast="precomputed"``):
    cost_aware lock (reference, must reproduce 74,295 EUR)
    cvar | history      lambda 0, 2
    cvar | fan_residual lambda 0, 0.5, 2 (pre-declared), 5
Daily-cash risk: CVaR5 = mean of the worst 5 % delivery days; block-bootstrap 90 % CIs vs the lock.
The intraday layer is not stacked: with the only available ID proxy (ID mid = DA) a post-DA
re-optimisation overwrites any locked DA plan with the realised price, so it cannot tell CVaR arms
apart (documented in docs/CVAR.md).

    python packages/simulator/scripts/run_cvar_fan_sim.py      # 7 replays, ~5 min, < 0.4 GB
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
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _daily_cash, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
V013_LAG1RES_NET = 74_295.0
PRE_DECLARED = ("fan_residual", 2.0)
ARMS = [("cost_aware", None, None), ("cvar", "history", 0.0), ("cvar", "history", 2.0),
        ("cvar", "fan_residual", 0.0), ("cvar", "fan_residual", 0.5), ("cvar", "fan_residual", 2.0),
        ("cvar", "fan_residual", 5.0)]


def cvar_days(d: pd.Series, q: float = 0.05) -> float:
    """Mean of the worst ``q`` share of daily cash (a loss-side tail of the P&L, EUR/day)."""
    v = np.sort(d.to_numpy(float))
    k = max(1, int(np.ceil(q * len(v))))
    return float(v[:k].mean())


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: run run_fan_calibration_sim.py once to create the ML fan dump", file=sys.stderr)
        return 2
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, daily = {}, {}
    for pol, sc, lam in ARMS:
        name = "lock" if pol == "cost_aware" else f"cvar|{sc}|{lam:g}"
        cfg = SimConfig(costs=costs, policy=pol, project_soc=True, forecast="precomputed", info_set="published",
                        precomputed_fans=fans, cvar_lambda=lam if lam is not None else 2.0,
                        cvar_scenarios=sc or "history")
        s = run_simulation(scen, cfg)
        d, mc, efc = _daily_cash(s, costs)
        daily[name] = d
        log = s["config"].get("cvar_log") if isinstance(s.get("config"), dict) else None
        log = log if log is not None else s.get("cvar_log", [])
        fb = sum(1 for e in (log or []) if e["source"] != "fan_residual")
        rows[name] = {"policy": pol, "scenarios": sc, "lambda": lam,
                      "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]), "market_cash_net_fee_eur": mc,
                      "efc": efc, "daily_cvar5_eur": cvar_days(d), "worst_day_eur": float(d.min()),
                      "daily_std_eur": float(d.std()), "days": int(len(d)),
                      "loss_days": int((d < 0).sum()), "sum_of_daily_losses_eur": float(d[d < 0].sum()),
                      "idle_days_abs_cash_below_1eur": int((d.abs() < 1.0).sum()),
                      "fan_residual_fallback_days": fb if sc == "fan_residual" else None,
                      "pf_oracle_net_eur": float(s["pnl"]["perfect_foresight_net_eur"]),
                      "killed": bool(s["risk"]["killed"])}
        r = rows[name]
        print(f"{name:22s} net {r['net_after_wear_and_fee_eur']:9.0f} EFC {efc:6.1f} CVaR5/day {r['daily_cvar5_eur']:8.1f} "
              f"worst {r['worst_day_eur']:8.1f} loss days {r['loss_days']} losses {r['sum_of_daily_losses_eur']:.0f} "
              f"idle {r['idle_days_abs_cash_below_1eur']}  {time.time() - t0:.0f}s", flush=True)
        del s
        gc.collect()
    ci = {}
    for name in daily:
        if name != "lock":
            ci[f"{name} minus lock"] = block_bootstrap_mean_diff_ci(daily[name], daily["lock"], block=7, n_boot=400, alpha=0.10, seed=0)
    for lam in (0.0, 2.0):
        a, b = f"cvar|fan_residual|{lam:g}", f"cvar|history|{lam:g}"
        ci[f"{a} minus {b}"] = block_bootstrap_mean_diff_ci(daily[a], daily[b], block=7, n_boot=400, alpha=0.10, seed=0)
    # bootstrap CI of the CVaR5 difference (pre-declared arm vs lock), weekly blocks
    rng = np.random.default_rng(0)
    a, b = daily[f"cvar|{PRE_DECLARED[0]}|{PRE_DECLARED[1]:g}"], daily["lock"]
    common = a.index.intersection(b.index)
    a, b = a.loc[common].to_numpy(), b.loc[common].to_numpy()
    n, blk = len(a), 7
    diffs = []
    for _ in range(400):
        st = rng.integers(0, n - blk + 1, int(np.ceil(n / blk)))
        ix = (st[:, None] + np.arange(blk)).ravel()[:n]
        diffs.append(cvar_days(pd.Series(a[ix])) - cvar_days(pd.Series(b[ix])))
    cvar_ci = {"mean_diff": cvar_days(pd.Series(a)) - cvar_days(pd.Series(b)),
               "lo": float(np.quantile(diffs, 0.05)), "hi": float(np.quantile(diffs, 0.95)), "alpha": 0.10, "block": blk}
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "gate_closure": "12:00 Europe/Berlin D-1", "info_set": "published", "fundamentals_vintage": "lag1-res",
           "forecast": "precomputed ML lag1-res fans (v0.13.0 dump)",
           "costs": {"fee_eur_per_mwh": costs.fee_eur_per_mwh, "wear_eur_per_mwh_ASSUMED": 5.0},
           "cvar": {"alpha": 0.05, "n_scenarios": 60, "pre_declared": {"scenarios": PRE_DECLARED[0], "lambda": PRE_DECLARED[1]},
                    "fan_residual": "P50(D) + (realised - P50) of the last 60 public delivery days, by Berlin clock hour; "
                                    "falls back to history scenarios when < 10 such days exist"},
           "v013_lag1res_net_eur": V013_LAG1RES_NET, "arms": rows, "daily_cash_ci": ci,
           "daily_cvar5_diff_ci_pre_declared_vs_lock": cvar_ci,
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    pd.DataFrame(daily).to_csv(OUT / "cvar_fan_sim_daily_cash.csv", float_format="%.2f")
    (OUT / "cvar_fan_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")

    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for sc, mk in (("history", "s"), ("fan_residual", "o")):
        ks = [k for k in rows if rows[k]["scenarios"] == sc]
        ax[0].plot([rows[k]["daily_cvar5_eur"] for k in ks], [rows[k]["net_after_wear_and_fee_eur"] / 1e3 for k in ks],
                   marker=mk, label=f"CVaR LP, {sc} scenarios")
        for k in ks:
            ax[0].annotate(f"λ={rows[k]['lambda']:g}", (rows[k]["daily_cvar5_eur"], rows[k]["net_after_wear_and_fee_eur"] / 1e3), fontsize=7)
    ax[0].scatter([rows["lock"]["daily_cvar5_eur"]], [rows["lock"]["net_after_wear_and_fee_eur"] / 1e3], marker="*", s=120,
                  color="k", label="cost-aware P50 lock", zorder=4)
    ax[0].set_xlabel("Daily-cash CVaR5 (mean of worst 5 % days, €/day; higher = safer)")
    ax[0].set_ylabel("Net after wear + fee (k€)")
    ax[0].set_title("Return vs tail risk, 2025-11-01 → 2026-10-30 (paper)", fontsize=9)
    ax[0].legend(fontsize=7); ax[0].grid(alpha=0.3)
    ks = [k for k in rows if k != "lock"]
    m = [ci[f"{k} minus lock"]["mean_diff"] for k in ks]
    lo = [ci[f"{k} minus lock"]["ci_low"] for k in ks]
    hi = [ci[f"{k} minus lock"]["ci_high"] for k in ks]
    y = np.arange(len(ks))
    ax[1].errorbar(m, y, xerr=[np.subtract(m, lo), np.subtract(hi, m)], fmt="o", capsize=3)
    ax[1].axvline(0, color="k", lw=0.8)
    ax[1].set_yticks(y, ks, fontsize=7)
    ax[1].set_xlabel("Δ €/day vs lock (90 % block-bootstrap CI)")
    ax[1].set_title("Mean daily cash vs the cost-aware lock", fontsize=9)
    ax[1].grid(alpha=0.3)
    fig.suptitle("GridPilot v0.15.0 - CVaR on the ML fan's own errors (paper trading only, no orders)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "cvar_fan_sim.png", dpi=130)
    print(json.dumps({k: v for k, v in res.items() if k in ("daily_cash_ci", "daily_cvar5_diff_ci_pre_declared_vs_lock")}, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

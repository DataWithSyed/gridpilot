#!/usr/bin/env python3
"""Warranty EFC budgets inside the tick-by-tick paper simulator (paper only; no orders, no exchange).

Replays the Energy-Charts DE-LU day-ahead year 2025-11-01 → 2026-10-30 hour by hour. Gate closure is
at 12:00 Europe/Berlin on D-1. The agent uses the causal rolling 90-day hour-of-day quantiles
(``--forecast rolling90``, 100 warm-up days visible to the forecaster only) and plans D+1 from the SoC
its locked D plan reaches at midnight. Budget arms (``EfcBudget``, ASSUMED 365 units/yr, ≤ 2/day):

* wear addend 5 €/MWh (the published, still ASSUMED preset): none / bank / shadow λ_max 5
* wear addend 1.63 €/MWh (NREL-derived physics value, v0.7.0): none / bank / shadow 5 / bank on the
  nameplate-discharge basis

The first block (rolling90, projected SoC, no budget) is checked against the batch backtest lock.

    python packages/simulator/scripts/run_efc_budget_sim.py      # ~15-20 min, single core, < 1 GB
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

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from gridpilot_backtest.costs import SOURCED_COSTS  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402

CACHE = ROOT / "packages" / "forecast" / "data" / "cache" / "de_lu_hourly.csv.gz"
START, END, WARMUP = "2025-11-01", "2026-10-30 23:00", 100
PHYS = 1.63
OUT = ROOT / "packages" / "simulator" / "benchmarks"  # results/ is git-ignored (scratch runs)
ARMS = {
    "wear5|none": dict(wear=5.0, efc_budget="none"),
    "wear5|bank": dict(wear=5.0, efc_budget="bank"),
    "wear5|shadow5": dict(wear=5.0, efc_budget="shadow"),
    "phys|none": dict(wear=PHYS, efc_budget="none"),
    "phys|bank": dict(wear=PHYS, efc_budget="bank"),
    "phys|shadow5": dict(wear=PHYS, efc_budget="shadow"),
    "phys|bank|nameplate": dict(wear=PHYS, efc_budget="bank", warranty_basis="nameplate_discharge"),
}


def main() -> int:
    t0 = time.time()
    scen = load_scenario("historical", cache=CACHE, start=START, end=END, warmup_days=WARMUP)
    rows, daily = {}, {}
    for name, a in ARMS.items():
        cfg = SimConfig(costs=replace(SOURCED_COSTS, degradation_eur_per_mwh=a["wear"]), policy="cost_aware",
                        forecast="rolling90", project_soc=True, efc_budget=a["efc_budget"], efc_lambda_max=5.0,
                        warranty_basis=a.get("warranty_basis", "efc"))
        s = run_simulation(scen, cfg)
        act = s["actions"]
        gin, gout, px = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy(), act["price"].fillna(0.0).to_numpy()
        thr = gin + gout
        cash = px * (gout - gin) - SOURCED_COSTS.fee_eur_per_mwh * thr  # market cash net of fee (wear not deducted)
        day = pd.to_datetime(act["ts"], utc=True).dt.tz_convert("Europe/Berlin").dt.date
        d = pd.Series(cash, index=day.to_numpy()).groupby(level=0).sum()
        daily[name] = d
        efc = float(thr.sum() / (2 * 2.0))
        wb = s.get("warranty_budget") or {}
        rows[name] = {"wear_eur_per_mwh": a["wear"], "budget": a["efc_budget"], "basis": a.get("warranty_basis", "efc"),
                      "market_cash_net_fee_eur": float(cash.sum()), "efc": efc,
                      "discharge_over_nameplate": float(gout.sum() / 2.0),
                      "max_daily_efc": float(pd.Series(thr).groupby(day.to_numpy()).sum().max() / 4.0),
                      "net_after_wear_and_fee_eur": float(s["pnl"]["ml_net_eur"]),
                      "pf_oracle_gross_eur": float(s["pnl"]["perfect_foresight_gross_eur"]),
                      "budget_units_used": wb.get("units_used"), "scheduled_days": wb.get("scheduled_days"),
                      "killed": bool(s["risk"]["killed"])}
        r = rows[name]
        print(f"{name:22s} cash {r['market_cash_net_fee_eur']:9.0f}  EFC {efc:6.1f}  npd {r['discharge_over_nameplate']:6.1f} "
              f" max/day {r['max_daily_efc']:.2f}  {time.time()-t0:.0f}s", flush=True)
        del s, act
        gc.collect()
    ci = {}
    for a, b in (("wear5|bank", "wear5|none"), ("wear5|shadow5", "wear5|bank"), ("phys|bank", "wear5|none"),
                 ("phys|shadow5", "phys|bank"), ("phys|bank|nameplate", "phys|bank")):
        ci[f"{a} minus {b}"] = block_bootstrap_mean_diff_ci(daily[a], daily[b], block=7, n_boot=400, alpha=0.10, seed=0)
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [START, END], "warmup_days": WARMUP,
           "forecast": "rolling 90-day hour-of-day quantiles (causal)", "gate_closure": "12:00 Europe/Berlin D-1",
           "cash_definition": "market cash net of sourced fee 0.015 €/MWh; wear not deducted (comparable with the batch backtests)",
           "assumed": {"warranty_units_per_year": 365, "daily_max_units": 2, "shadow_lambda_max": 5, "bank_ref": 30,
                       "wear_preset_eur_per_mwh": 5.0, "physics_wear_eur_per_mwh": PHYS},
           "batch_reference": {"addend5_cash_net_fee_eur": 69_535, "addend5_after_wear_eur": 60_379, "phys_uncapped_cash_eur": 73_051,
                               "bank_phys_y1_cash_eur": 66_198, "shadow5_phys_y1_cash_eur": 67_261, "bank_nameplate_phys_y1_cash_eur": 67_017,
                               "source": "packages/forecast/results degradation_sweep.json, warranty_variants.json (SoH 1.0)"},
           "arms": rows, "daily_cash_ci": ci, "elapsed_s": time.time() - t0}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "efc_budget_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    lines = ["# Warranty EFC budgets in the tick-by-tick paper simulator (paper only)", "",
             f"Window {START} → {END}, Energy-Charts DE-LU day-ahead (CC BY 4.0), {WARMUP} warm-up days visible to the forecaster only. "
             f"Forecast: {res['forecast']}. Gate closure {res['gate_closure']}. Cash: {res['cash_definition']}. "
             "ASSUMED warranty 365 units/yr, ≤ 2/day; shadow λ_max 5, bank ref 30.", "",
             "| Arm | Wear €/MWh | Budget | Basis | Market cash net of fee (€) | EFC | Discharge / nameplate | Max EFC/day | Net after wear + fee (€) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for n, r in rows.items():
        lines.append(f"| `{n}` | {r['wear_eur_per_mwh']:g} | {r['budget']} | {r['basis']} | {r['market_cash_net_fee_eur']:,.0f} | {r['efc']:.1f} | "
                     f"{r['discharge_over_nameplate']:.1f} | {r['max_daily_efc']:.2f} | {r['net_after_wear_and_fee_eur']:,.0f} |")
    lines += ["", f"Perfect-foresight oracle (gross, labelled, uses look-ahead): {rows['wear5|none']['pf_oracle_gross_eur']:,.0f} € at wear 5.",
              "Batch backtest references (same year, forecast and fees; cash net of fee, SoH 1.0): wear 5 uncapped 69,535 € (457.8 EFC; 60,379 € after the wear charge), "
              "wear 1.63 uncapped 73,051 € (561.1 EFC), bank 66,198 €, shadow 5 67,261 €, bank on the nameplate basis 67,017 €.",
              "", "Daily cash differences (7-day block bootstrap, 400 draws, 90 % CI):"]
    lines += [f"- {k}: {v['mean_diff']:+.2f} €/day [{v['ci_low']:.2f}, {v['ci_high']:.2f}]" for k, v in ci.items()]
    lines += ["", "Paper trading only. No exchange connectivity, no orders. Not real-money performance."]
    (OUT / "EFC_BUDGET_SIM.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

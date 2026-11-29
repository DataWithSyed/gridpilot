#!/usr/bin/env python3
"""Diagnostic for ML_FORECAST_SIM.md: why does the batch ML backtest (65,473 €) earn less than the same
forecaster locked at gate closure in the simulator? Re-runs the batch harness (PaperAgent +
MLCostAwareForecastDrivenLP, sourced fees, wear 5, no warm-up, 2025-11-01 → 2026-10-30) with the LP
re-solved every hour (published setting) and solved once per day at 00:00. Paper trading only.

    python packages/simulator/scripts/diag_batch_reopt.py     # ~80 min, single core (two 12-month batch runs)
"""
from __future__ import annotations

import gc
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages"))
from _srcpaths import add_src_paths  # noqa: E402

add_src_paths(ROOT)

import pandas as pd  # noqa: E402

from gridpilot_backtest.costs import SOURCED_COSTS, apply_costs_to_actions  # noqa: E402
from gridpilot_core.agent import PaperAgent  # noqa: E402
from gridpilot_core.battery import BatteryConfig  # noqa: E402
from gridpilot_core.risk import RiskLimits  # noqa: E402
from gridpilot_forecast.cost_aware_lp import MLCostAwareForecastDrivenLP  # noqa: E402
from gridpilot_forecast.fundamentals import build_fundamentals_panels, load_fundamentals, slice_window  # noqa: E402

CACHE = ROOT / "packages" / "forecast" / "data" / "cache" / "de_lu_hourly.csv.gz"
OUT = ROOT / "packages" / "simulator" / "benchmarks" / "diag_batch_reopt.json"


def main() -> int:
    t0 = time.time()
    raw = slice_window(load_fundamentals(CACHE), "2025-11-01", "2026-10-30")
    fund = build_fundamentals_panels(raw)
    s = raw["price"].astype(float).copy()
    s.index = s.index.tz_convert("Europe/Berlin")
    prices = s.resample("h").mean().dropna()
    res = {"window": ["2025-11-01", "2026-10-30"], "n_hours": int(len(prices)), "paper_trading_only": True, "arms": {}}
    for name, reopt in (("hourly_reopt", True), ("daily_once", False)):
        strat = MLCostAwareForecastDrivenLP(lookback_days=90, refit_every_days=7, use_fundamentals=True, calibrate=True,
                                            calibrator_kind="rolling", fundamentals=fund, costs=SOURCED_COSTS)
        strat._inner.reoptimize_each_hour = reopt
        out = PaperAgent(BatteryConfig(power_mw=1.0, energy_mwh=2.0, degradation_eur_per_mwh=0.0), strat,
                         RiskLimits(max_cycles_per_day=2.0, max_drawdown_eur=20000.0)).run(prices)
        priced = apply_costs_to_actions(out.actions, SOURCED_COSTS)
        acts = out.actions
        notes = acts["note"].value_counts().to_dict() if "note" in acts.columns else {}
        res["arms"][name] = {"net_eur": float(priced["final_cash_eur"]),
                             "throughput_mwh": float(priced["throughput_mwh"]),
                             "cycles": float(out.summary.get("total_cycles", float("nan"))),
                             "gross_cash_eur": float(out.summary["final_cash_eur"]), "notes": {str(k): int(v) for k, v in notes.items()},
                             "elapsed_s": time.time() - t0}
        print(name, json.dumps(res["arms"][name]), flush=True)
        del strat, out, priced
        gc.collect()
    OUT.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

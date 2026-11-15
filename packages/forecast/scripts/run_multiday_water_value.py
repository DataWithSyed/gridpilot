#!/usr/bin/env python3
"""Inter-day (multi-day) water value: 48-h receding horizon vs end-of-day-empty policies.

Paper trading only. Window 2025-11-01 → 2026-10-30 (Europe/Berlin), same causal
90-day hour-of-day climatology fan and sourced fee preset as
``run_gate_closure_bidding.py``. At the D-1 12:00 gate closure the only
information about D+1 is the same history, so the D+1 proxy is the
climatology P50 evaluated on D+1's hours (ex-ante by construction).

Policies (each with its own SoC and cash):
  schedule             locked cost-aware P50 schedule, 24-h LP (published baseline)
  schedule_48h         lock day D of a 48-h LP over [P50 D, proxy P50 D+1]
  water_value_bid      water-value bid curves, 24-h water values (published)
  water_value_bid_48h  water-value bid curves, water values from the 48-h path
  *_oracle48           same two 48-h policies with REALISED D+1 prices as the
                       D+1 path. ORACLE (not knowable at gate closure): an upper
                       bound on what any inter-day / terminal-SoC value could add.
                       The last window day has no realised D+1 in the cache and
                       falls back to the climatology proxy.

Stored energy at the end of the window is reported and marked at the last
day's P50 mean x eta_d as a sensitivity (not added to cash).
"""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PKG = Path(__file__).resolve().parents[3]
for extra in (
    PKG / "packages" / "forecast" / "src",
    PKG / "packages" / "core" / "src",
    PKG / "packages" / "backtest" / "src",
    PKG / "packages" / "risk" / "src",
    ROOT / "scripts",
):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from gridpilot_backtest.costs import get_cost_preset  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_core.battery import BatteryConfig  # noqa: E402
from gridpilot_forecast.bid_curves import (  # noqa: E402
    build_water_value_curves_for_day,
    clear_day_curves,
    evaluate_day,
    extended_horizon_schedule,
    multiday_water_values,
    next_day_index,
    policy_summary,
    rolling_hod_quantiles,
    settle_locked_schedule,
)
from gridpilot_forecast.fundamentals import load_fundamentals  # noqa: E402
from run_gate_closure_bidding import LOOKBACK_DAYS, _day_slice, _days, _to_berlin  # noqa: E402

START = "2025-11-01"
END = "2026-10-30"
POLICIES = ("schedule", "schedule_48h", "water_value_bid", "water_value_bid_48h",
            "schedule_oracle48", "water_value_bid_oracle48")
PAIRS = {
    "schedule_48h_minus_schedule": ("schedule_48h", "schedule"),
    "water_value_bid_48h_minus_water_value_bid": ("water_value_bid_48h", "water_value_bid"),
    "water_value_bid_48h_minus_schedule": ("water_value_bid_48h", "schedule"),
    "water_value_bid_48h_minus_schedule_48h": ("water_value_bid_48h", "schedule_48h"),
    "ORACLE_schedule_oracle48_minus_schedule": ("schedule_oracle48", "schedule"),
    "ORACLE_water_value_bid_oracle48_minus_water_value_bid": ("water_value_bid_oracle48", "water_value_bid"),
}


def run(*, costs_name: str = "sourced", start: str = START, end: str = END, out_dir: Path | None = None) -> dict:
    costs = get_cost_preset(costs_name)
    battery = BatteryConfig()
    raw = load_fundamentals(ROOT / "data" / "cache" / "de_lu_hourly.csv.gz")
    prices = _to_berlin(raw["price"])
    del raw
    gc.collect()
    days = _days(prices, start, end)
    soc = {k: battery.initial_soc for k in POLICIES}
    cash = {k: 0.0 for k in POLICIES}
    thru = {k: 0.0 for k in POLICIES}
    daily = {k: [] for k in POLICIES}
    held_overnight = {k: [] for k in ("schedule", "schedule_48h")}
    wv_last = {"24h": [], "48h": []}
    n_hours = 0
    n_oracle_fallback = 0
    last_p50_mean = float("nan")
    t0 = time.time()
    for i, day in enumerate(days):
        px = _day_slice(prices, day)
        if px.empty:
            continue
        hist = prices[prices.index < px.index[0]]
        fan = rolling_hod_quantiles(hist, px.index, lookback_days=LOOKBACK_DAYS)
        nxt = rolling_hod_quantiles(hist, next_day_index(px.index), lookback_days=LOOKBACK_DAYS)[0.50]
        ev = evaluate_day(
            px, fan[0.10], fan[0.50], fan[0.90], battery, costs,
            soc_schedule=soc["schedule"], soc_quantile=battery.initial_soc, soc_anchored=battery.initial_soc,
            soc_water=soc["water_value_bid"], p50_next=nxt,
            soc_schedule_48h=soc["schedule_48h"], soc_water_48h=soc["water_value_bid_48h"],
        )
        nidx = next_day_index(px.index)
        real_next = prices.reindex(nidx)
        oracle_next = real_next if not real_next.isna().any() else nxt  # last day: no realised D+1
        n_oracle_fallback += int(real_next.isna().any())
        plan_o = extended_horizon_schedule(fan[0.50], oracle_next, battery, soc["schedule_oracle48"], costs)
        ev["schedule_oracle48"] = settle_locked_schedule(plan_o, px, battery, soc["schedule_oracle48"])
        wv_o = multiday_water_values(fan[0.50], oracle_next, battery, soc["water_value_bid_oracle48"], costs)
        cur_o = build_water_value_curves_for_day(fan[0.10], fan[0.50], fan[0.90], wv_o, battery, costs)
        ev["water_value_bid_oracle48"] = clear_day_curves(cur_o, px, battery, soc["water_value_bid_oracle48"])
        for k in POLICIES:
            s = policy_summary(ev[k], costs, initial_cash=cash[k])
            daily[k].append((day, float(s["final_cash_eur"]) - cash[k]))
            cash[k] = float(s["final_cash_eur"])
            soc[k] = float(s["end_soc"])
            thru[k] += float(s.get("throughput_mwh_day") or 0.0)
        for k in held_overnight:
            held_overnight[k].append(soc[k])
        wv_last["24h"].append(float(ev["water_values"].iloc[-1]))
        wv_last["48h"].append(float(ev["water_values_48h"].iloc[-1]))
        last_p50_mean = float(fan[0.50].mean())
        n_hours += len(px)
        del ev, fan, nxt, px, hist
        if (i + 1) % 30 == 0:
            gc.collect()
            print(f"  {i+1}/{len(days)}  " + "  ".join(f"{k}={cash[k]:.0f}" for k in POLICIES)
                  + f"  {time.time()-t0:.0f}s", flush=True)

    ser = {k: pd.Series({d: v for d, v in daily[k]}, dtype=float) for k in POLICIES}
    cis = {name: block_bootstrap_mean_diff_ci(ser[a], ser[b], block=7, n_boot=400, alpha=0.10, seed=0)
           for name, (a, b) in PAIRS.items()}
    floor = battery.soc_min
    stored = {k: (soc[k] - floor) * battery.energy_mwh for k in POLICIES}
    res = {
        "paper_trading_only": True,
        "window": {"start": start, "end": end, "n_days": len(days), "n_hours": n_hours},
        "gate_closure": "12:00 Europe/Berlin on D-1",
        "forecast": "Causal 90-day hour-of-day climatology P10/P50/P90; D+1 proxy = same climatology P50 on D+1 hours",
        "costs": costs.to_dict(),
        "battery": {"power_mw": battery.power_mw, "energy_mwh": battery.energy_mwh,
                    "soc_min": battery.soc_min, "soc_max": battery.soc_max},
        "final_cash_eur": cash,
        "cycles": {k: thru[k] / (2.0 * battery.energy_mwh) for k in POLICIES},
        "end_soc": soc,
        "end_stored_energy_above_floor_mwh": stored,
        "end_stored_energy_marked_eur": {k: stored[k] * last_p50_mean * battery.eta_discharge for k in POLICIES},
        "mean_end_of_day_soc": {k: float(pd.Series(v).mean()) for k, v in held_overnight.items()},
        "share_days_ending_above_floor": {k: float((pd.Series(v) > floor + 1e-6).mean()) for k, v in held_overnight.items()},
        "mean_last_hour_water_value_eur_mwh": {k: float(pd.Series(v).mean()) for k, v in wv_last.items()},
        "bootstrap_daily_mean_diff_eur": cis,
        "oracle_days_with_climatology_fallback": n_oracle_fallback,
        "elapsed_s": time.time() - t0,
    }
    out = Path(out_dir or (ROOT / "results"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "multiday_water_value.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    md = _render(res)
    (out / "MULTIDAY_WATER_VALUE.md").write_text(md, encoding="utf-8")
    print(md)
    return res


def _ci(c: dict) -> str:
    if c.get("mean_diff") is None:
        return "n/a"
    verdict = "improved" if c["ci_low"] > 0 else ("worse" if c["ci_high"] < 0 else "not significant")
    return f"{c['mean_diff']:+.2f} €/day, 90% CI [{c['ci_low']:.2f}, {c['ci_high']:.2f}] — {verdict}"


def _render(r: dict) -> str:
    fc, cy, b = r["final_cash_eur"], r["cycles"], r["bootstrap_daily_mean_diff_eur"]
    rows = "\n".join(
        f"| `{k}` | {fc[k]:,.0f} | {cy[k]:.0f} | {r['end_soc'][k]:.2f} |" for k in POLICIES
    )
    return f"""# Inter-day water value (48-h receding horizon), paper only

Window {r['window']['start']} → {r['window']['end']} ({r['window']['n_days']} days, {r['window']['n_hours']} h). Gate closure {r['gate_closure']}.
Forecast: {r['forecast']}. Costs: sourced preset (fee {r['costs'].get('fee_eur_per_mwh')} / slippage {r['costs'].get('slippage_eur_per_mwh')} / degradation {r['costs'].get('degradation_eur_per_mwh')} €/MWh). Battery 1 MW / 2 MWh.

| Policy | Paper cash (€) | Cycles | End SoC |
|---|---|---|---|
{rows}

Block-bootstrap (7-day blocks, 400 draws) mean daily difference:

- 48-h lock vs 24-h lock: {_ci(b['schedule_48h_minus_schedule'])}
- 48-h water-value bids vs 24-h water-value bids: {_ci(b['water_value_bid_48h_minus_water_value_bid'])}
- 48-h water-value bids vs 24-h lock: {_ci(b['water_value_bid_48h_minus_schedule'])}
- 48-h water-value bids vs 48-h lock: {_ci(b['water_value_bid_48h_minus_schedule_48h'])}
- ORACLE 48-h lock (realised D+1) vs 24-h lock: {_ci(b['ORACLE_schedule_oracle48_minus_schedule'])}
- ORACLE 48-h water-value bids (realised D+1) vs 24-h water-value bids: {_ci(b['ORACLE_water_value_bid_oracle48_minus_water_value_bid'])}

Mean last-hour water value: 24-h {r['mean_last_hour_water_value_eur_mwh']['24h']:.2f} vs 48-h {r['mean_last_hour_water_value_eur_mwh']['48h']:.2f} €/MWh.
Mean end-of-day SoC: lock 24-h {r['mean_end_of_day_soc']['schedule']:.3f} vs 48-h {r['mean_end_of_day_soc']['schedule_48h']:.3f}; days ending above the SoC floor {100*r['share_days_ending_above_floor']['schedule']:.1f}% vs {100*r['share_days_ending_above_floor']['schedule_48h']:.1f}%.
Stored energy at window end, marked at last P50 mean × η_d (not in cash): {", ".join(f"{k} {v:,.0f} €" for k, v in r['end_stored_energy_marked_eur'].items())}.

`*_oracle48` rows use realised D+1 prices (ORACLE, upper bound only; {r['oracle_days_with_climatology_fallback']} day(s) fell back to the climatology proxy).

Paper trading only; no orders are sent anywhere. Climatology fan only (no ML walk-forward in this run). Not comparable to the published cost-aware ML 65,473 € path.
"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--costs", default="sourced")
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=END)
    a = ap.parse_args()
    run(costs_name=a.costs, start=a.start, end=a.end)

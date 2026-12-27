#!/usr/bin/env python3
"""Scenario check for Exclusive Links sell children dropped despite a forecast above the floor (v0.27.0).

Paper trading only: no orders, no exchange connectivity.

v0.25.0 dropped-child-aware (dca) candidates flag a discharge hour only when the candidate's own ex-ante
path is below the sell floor. v0.27.0 adds discharge hours whose fan-residual scenario probability of a
realised price below the sell floor is >= threshold (default tested 0.5), and re-optimises the candidate
with discharge forbidden there. Scenarios: today's P50 + the ML fan's own errors on the last 60 public
delivery days (v0.15.0 fan_residual_scenarios), shifted to the candidate's own path.

Pre-declared before the run:
  PRIMARY   W1 2023-11-01 -> 2024-10-30 (earliest year), N = 0: ext13 + scenario-drop(0.5) minus ext13 + dca,
            daily net EUR, 7-day moving-block bootstrap 95 % CI (1000 draws, seed 0)
  stability same contrast on W2 2024-11-01 -> 2025-10-30, W3 2025-11-01 -> 2026-10-30 and pooled
  secondary N = 0: scenario-drop minus ext13; threshold sensitivity 0.3 and 0.7 vs dca;
            N = 1,000 MW impact-aware (linear slope PROXY): scenario-drop(0.5) minus dca

    python packages/simulator/scripts/run_xlinks_scenario_drop_sim.py
"""
from __future__ import annotations

import gc
import json
import sys
import time
from collections import Counter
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
from gridpilot_forecast.exclusive_links import resolve_candidates  # noqa: E402
from gridpilot_forecast.price_impact import per_unit_impact  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.multiyear import check_windows_disjoint, stratified_block_bootstrap_ci  # noqa: E402
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402
from run_price_impact_sim import _daily, slope_proxy  # noqa: E402
from run_xlinks_multiyear_sim import DUMP_W1, W1_END, W1_START, slope_before  # noqa: E402
from run_xlinks_oos_sim import DUMP as DUMP_PREV  # noqa: E402
from run_xlinks_oos_sim import OOS_END, OOS_START, prev_slope_proxy  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
WINDOWS = {"w1_2023_24": (DUMP_W1, W1_START, W1_END),
           "w2_2024_25": (DUMP_PREV, OOS_START, OOS_END),
           "w3_2025_26": (DUMP, START, END)}
PRE_DECLARED = {"primary": "W1 2023-11-01 -> 2024-10-30, N=0: ext13+sdp50 minus ext13+dca",
                "stability": ["same contrast on W2, W3 and pooled over the three windows"],
                "secondary": ["N=0: ext13+sdp50 minus ext13", "N=0: thresholds 0.3 and 0.7 minus dca",
                               "N=1000 impact-aware: ext13+sdp50 minus ext13+dca"]}
# arm -> (menu, dca, scenario threshold)
ARMS = {"lock": ("lock", False, None), "ext13": ("ext13", False, None), "ext13_dca": ("ext13", True, None),
        "ext13_sdp50": ("ext13", False, 0.5), "ext13_sdp30": ("ext13", False, 0.3),
        "ext13_sdp70": ("ext13", False, 0.7)}
FLEETS = {0: tuple(ARMS), 1000: ("ext13_dca", "ext13_sdp50")}


def _ci(a, b):
    return block_bootstrap_mean_diff_ci(a, b, block=7, n_boot=1000, alpha=0.05, seed=0)


def run_window(wname, fans, start, end, slope):
    scen = load_scenario("historical", cache=CACHE, start=start, end=end, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    rows, dnet = [], {}
    t0 = time.time()
    for n, arms in FLEETS.items():
        k = per_unit_impact(slope["slope_eur_mwh_per_mw"], n)
        for arm in arms:
            menu, dca, thr = ARMS[arm]
            kw = {} if menu == "lock" else {"xlinks_candidates": resolve_candidates(menu), "spread_margin_mult": 1.0,
                                            "xlinks_dropped_child_aware": dca,
                                            "xlinks_scenario_drop_threshold": thr}
            cfg = SimConfig(costs=costs, policy="cost_aware" if menu == "lock" else "exclusive_links", project_soc=True,
                            forecast="precomputed", info_set="published", precomputed_fans=fans,
                            price_impact_eur_mwh_per_mw=k, impact_aware_planning=(n > 0), **kw)
            s = run_simulation(scen, cfg)
            log = (s.get("exclusive_links") or {}).get("log") or []
            sd = [e for e in log if e.get("scenario_drop")]
            changed = sum(1 for e in sd for c in e["scenario_drop"] if c.get("changed"))
            scen_only_days = sum(1 for e in sd if any(c.get("scenario_only_hours") for c in e["scenario_drop"]))
            no_scen = sum(1 for e in log if "scenario_drop_n_scenarios" in e and e["scenario_drop_n_scenarios"] == 0)
            dn = _daily(s, costs)
            dn.index = pd.to_datetime(dn.index)
            dnet[(arm, n)] = dn
            rows.append({"window": wname, "arm": arm, "fleet_mw": n, "k": k,
                         "net_eur": float(s["pnl"]["ml_net_eur"]), "net_eur_per_day": float(dn.mean()),
                         "net_loss_days": int((dn < -1e-9).sum()),
                         "days_with_dropped_children": int(sum(1 for e in log if e.get("n_dropped_children"))),
                         "days_with_flagged_candidates": len(sd), "candidates_replanned": int(changed),
                         "days_with_scenario_only_flags": int(scen_only_days),
                         "days_without_scenarios": int(no_scen),
                         "chosen": dict(Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted").most_common())})
            print(f"{wname:12s} N={n:5d} {arm:12s} net {rows[-1]['net_eur']:9.2f} replanned {changed} "
                  f"scen_only_days {scen_only_days} {time.time() - t0:.0f}s", flush=True)
            del s
            gc.collect()
    return rows, dnet


def main() -> int:
    t0 = time.time()
    for d, _, _ in WINDOWS.values():
        if not Path(d).exists():
            print(f"missing {d}: ML fan dump", file=sys.stderr)
            return 2
    check_windows_disjoint({w: (s, e) for w, (_, s, e) in WINDOWS.items()})
    slopes = {"w1_2023_24": slope_before(W1_START), "w2_2024_25": prev_slope_proxy(), "w3_2025_26": slope_proxy()}
    rows, daily = [], {}
    for wname, (dump, start, end) in WINDOWS.items():
        fans = _fans_from_summary(json.loads(Path(dump).read_text()))
        r, dn = run_window(wname, fans, start, end, slopes[wname])
        rows += r
        for key, v in dn.items():
            daily[(wname,) + key] = v
        del fans
        gc.collect()
    contrasts = {"sdp50_minus_dca": ("ext13_sdp50", "ext13_dca"), "sdp50_minus_ext13": ("ext13_sdp50", "ext13"),
                 "sdp30_minus_dca": ("ext13_sdp30", "ext13_dca"), "sdp70_minus_dca": ("ext13_sdp70", "ext13_dca"),
                 "dca_minus_ext13": ("ext13_dca", "ext13"), "sdp50_minus_lock": ("ext13_sdp50", "lock")}
    cis, diffs = {}, {}
    for wname in WINDOWS:
        cis[wname] = {"0": {c: _ci(daily[(wname, a, 0)], daily[(wname, b, 0)]) for c, (a, b) in contrasts.items()}}
        cis[wname]["1000"] = {"sdp50_minus_dca": _ci(daily[(wname, "ext13_sdp50", 1000)], daily[(wname, "ext13_dca", 1000)])}
        q = daily[(wname, "ext13_sdp50", 0)] - daily[(wname, "ext13_dca", 0)]
        diffs[wname] = {"days_better": int((q > 1e-6).sum()), "days_worse": int((q < -1e-6).sum()),
                        "largest_gains": {str(d.date()): round(float(x), 2) for d, x in q.nlargest(5).items() if x > 1e-6},
                        "largest_losses": {str(d.date()): round(float(x), 2) for d, x in q.nsmallest(5).items() if x < -1e-6}}
    pooled = {}
    for c, (a, b) in contrasts.items():
        pooled[c] = stratified_block_bootstrap_ci(
            {w: daily[(w, a, 0)] - daily[(w, b, 0)] for w in WINDOWS}, block=7, n_boot=1000, seed=0)
    pooled["sdp50_minus_dca_1000"] = stratified_block_bootstrap_ci(
        {w: daily[(w, "ext13_sdp50", 1000)] - daily[(w, "ext13_dca", 1000)] for w in WINDOWS},
        block=7, n_boot=1000, seed=0)
    res = {"paper_trading_only": True, "no_real_orders": True,
           "windows": {w: [s, e] for w, (_, s, e) in WINDOWS.items()}, "pre_declared": PRE_DECLARED,
           "slope_proxy_linear": slopes, "arms": rows, "daily_net_ci": cis, "pooled_ci": pooled,
           "daily_differences_sdp50_minus_dca": diffs,
           "method": "scenario-drop: v0.25.0 path-below-floor rule plus candidate discharge hours where the share of "
                     "fan-residual scenarios (last 60 public delivery days) below the sell floor is >= threshold; "
                     "candidate re-solved with discharge forbidden in flagged hours",
           "ci_note": "daily net = cash - fee - ASSUMED wear 5 EUR/MWh; 7-day moving-block bootstrap, 1000 draws, 95 %, seed 0; "
                      "pooled = stratified within-window block bootstrap",
           "assumed": "price taker at N=0; linear own-impact slope PROXY at N=1000; no PRB; hourly blocks; "
                      "fan-residual scenarios as the error distribution around each candidate path",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0", "runtime_s": round(time.time() - t0)}
    (OUT / "xlinks_scenario_drop_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    pd.concat({f"{w}|{a}|N={n}": v for (w, a, n), v in daily.items()}, axis=1).to_csv(
        OUT / "xlinks_scenario_drop_sim_daily_net.csv", float_format="%.2f")
    print(json.dumps(cis, indent=1, default=str))
    print(json.dumps(pooled, indent=1, default=str))
    print(json.dumps(diffs, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

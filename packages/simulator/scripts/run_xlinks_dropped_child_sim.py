#!/usr/bin/env python3
"""Dropped-child-aware Exclusive Links candidates (v0.25.0).

Paper trading only: no orders, no exchange connectivity.

v0.24.0 replayed the ext13 menu on the previous year and found one loss day against all6,
2025-05-10 (-87.63 EUR): ext13 accepted vol_hi, whose plan discharged at 12:00 between charges at
11:00, 13:00 and 14:00. The 12:00 sell child (floor 0) was out of the money and dropped, the battery
stayed full, the 14:00 charge was clipped, and the executed schedule charged at 11:00 (-22.88) instead
of 14:00 (-110.51). The candidate was planned as if every child cleared.

v0.25.0 adds an opt-in flag (SimConfig.xlinks_dropped_child_aware, CLI --xlinks-dropped-child-aware,
default off): a candidate whose plan discharges in hours where its own ex-ante price path is below
the sell floor is re-optimised on that path with discharge forbidden in those hours.

Pre-declared before the run:
  PRIMARY   previous-year window 2024-11-01 -> 2025-10-30 (where the failure was found), N = 0:
            ext13 + dropped-child-aware minus ext13, daily net EUR, 7-day block bootstrap 95 % CI
  check     reference window 2025-11-01 -> 2026-10-30, N = 0: the same contrast
  secondary both windows, N = 0: all6 + aware minus all6; ext13 + aware minus all6 (aware and plain);
            N = 1,000 MW impact-aware: ext13 + aware minus ext13; the 2025-05-10 day.

    python packages/simulator/scripts/run_xlinks_dropped_child_sim.py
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
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402
from run_price_impact_sim import _daily  # noqa: E402
from run_xlinks_oos_sim import DUMP as DUMP_PREV  # noqa: E402
from run_xlinks_oos_sim import OOS_END, OOS_START, prev_slope_proxy  # noqa: E402
from run_price_impact_sim import slope_proxy  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
PRE_DECLARED = {"primary": "previous-year window, N=0: ext13+dca minus ext13",
                "check": "reference window, N=0: ext13+dca minus ext13",
                "secondary": ["both windows, N=0: all6+dca minus all6",
                              "both windows, N=0: ext13+dca minus all6+dca and ext13 minus all6",
                              "both windows, N=1000 impact-aware: ext13+dca minus ext13",
                              "2025-05-10 daily net"]}
# arm label -> (menu, dropped_child_aware)
ARMS = {"lock": ("lock", False), "all6": ("all6", False), "all6_dca": ("all6", True),
        "ext13": ("ext13", False), "ext13_dca": ("ext13", True)}
FLEETS = {0: ("lock", "all6", "all6_dca", "ext13", "ext13_dca"), 1000: ("ext13", "ext13_dca")}
WINDOWS = {"previous_year": (DUMP_PREV, OOS_START, OOS_END), "reference": (DUMP, START, END)}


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
            menu, dca = ARMS[arm]
            kw = {} if menu == "lock" else {"xlinks_candidates": resolve_candidates(menu), "spread_margin_mult": 1.0,
                                            "xlinks_dropped_child_aware": dca}
            cfg = SimConfig(costs=costs, policy="cost_aware" if menu == "lock" else "exclusive_links", project_soc=True,
                            forecast="precomputed", info_set="published", precomputed_fans=fans,
                            price_impact_eur_mwh_per_mw=k, impact_aware_planning=(n > 0), **kw)
            s = run_simulation(scen, cfg)
            act = s["actions"]
            thr = float(act["grid_in_mwh"].sum() + act["grid_out_mwh"].sum())
            log = (s.get("exclusive_links") or {}).get("log") or []
            flagged = [e for e in log if e.get("dropped_child_aware")]
            changed = sum(1 for e in flagged for c in e["dropped_child_aware"] if c.get("changed"))
            dn = _daily(s, costs)
            dn.index = pd.to_datetime(dn.index)
            dnet[(arm, n)] = dn
            r = {"window": wname, "arm": arm, "menu": menu, "dropped_child_aware": dca, "fleet_mw": n, "k": k,
                 "net_eur": float(s["pnl"]["ml_net_eur"]), "net_eur_per_day": float(dn.mean()),
                 "throughput_mwh": thr, "net_loss_days": int((dn < -1e-9).sum()),
                 "outcomes": dict(Counter(e.get("outcome") for e in log)),
                 "chosen": dict(Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted").most_common()),
                 "days_with_dropped_children": int(sum(1 for e in log if e.get("n_dropped_children"))),
                 "days_with_expected_dropped_children": len(flagged), "candidates_replanned": int(changed),
                 "replanned_by_candidate": dict(Counter(c["candidate"] for e in flagged for c in e["dropped_child_aware"]
                                                        if c.get("changed")).most_common())}
            rows.append(r)
            print(f"{wname:13s} N={n:5d} {arm:9s} net {r['net_eur']:9.0f} thr {thr:7.0f} "
                  f"replanned {changed} {time.time()-t0:.0f}s", flush=True)
            del s
            gc.collect()
    cis = {"0": {"PRIMARY_ext13_dca_minus_ext13": _ci(dnet[("ext13_dca", 0)], dnet[("ext13", 0)]),
                 "all6_dca_minus_all6": _ci(dnet[("all6_dca", 0)], dnet[("all6", 0)]),
                 "ext13_dca_minus_all6_dca": _ci(dnet[("ext13_dca", 0)], dnet[("all6_dca", 0)]),
                 "ext13_minus_all6": _ci(dnet[("ext13", 0)], dnet[("all6", 0)]),
                 "ext13_dca_minus_lock": _ci(dnet[("ext13_dca", 0)], dnet[("lock", 0)]),
                 "ext13_minus_lock": _ci(dnet[("ext13", 0)], dnet[("lock", 0)])},
           "1000": {"ext13_dca_minus_ext13": _ci(dnet[("ext13_dca", 1000)], dnet[("ext13", 1000)])}}
    return rows, cis, dnet


def main() -> int:
    t0 = time.time()
    for d in (DUMP, DUMP_PREV):
        if not Path(d).exists():
            print(f"missing {d}: ML fan dump", file=sys.stderr)
            return 2
    slopes = {"previous_year": prev_slope_proxy(), "reference": slope_proxy()}
    rows, cis, daily = [], {}, {}
    for wname, (dump, start, end) in WINDOWS.items():
        fans = _fans_from_summary(json.loads(Path(dump).read_text()))
        r, c, dn = run_window(wname, fans, start, end, slopes[wname])
        rows += r
        cis[wname] = c
        for key, v in dn.items():
            daily[(wname,) + key] = v
        del fans
        gc.collect()
    day_check = {}
    for wname in WINDOWS:
        for n in FLEETS:
            for arm in FLEETS[n]:
                v = daily[(wname, arm, n)]
                if pd.Timestamp("2025-05-10") in v.index:
                    day_check[f"{wname}|{arm}|N={n}"] = round(float(v.loc[pd.Timestamp("2025-05-10")]), 2)
    diffs = {}
    for wname in WINDOWS:
        q = daily[(wname, "ext13_dca", 0)] - daily[(wname, "ext13", 0)]
        diffs[wname] = {"days_better": int((q > 1e-6).sum()), "days_worse": int((q < -1e-6).sum()),
                        "days_tied": int((q.abs() <= 1e-6).sum()),
                        "largest_gains": {str(d.date()): round(float(x), 2) for d, x in q.nlargest(5).items() if x > 1e-6},
                        "largest_losses": {str(d.date()): round(float(x), 2) for d, x in q.nsmallest(5).items() if x < -1e-6}}
        q2 = daily[(wname, "ext13_dca", 0)] - daily[(wname, "all6", 0)]
        diffs[wname]["ext13_dca_minus_all6_loss_days"] = {str(d.date()): round(float(x), 2) for d, x in q2[q2 < -1e-6].items()}
        q3 = daily[(wname, "ext13", 0)] - daily[(wname, "all6", 0)]
        diffs[wname]["ext13_minus_all6_loss_days"] = {str(d.date()): round(float(x), 2) for d, x in q3[q3 < -1e-6].items()}
    res = {"paper_trading_only": True, "no_real_orders": True,
           "windows": {w: [s, e] for w, (_, s, e) in WINDOWS.items()}, "pre_declared": PRE_DECLARED,
           "slope_proxy_linear": slopes, "arms": rows, "daily_net_ci": cis, "day_2025_05_10": day_check,
           "daily_differences_ext13_dca_minus_ext13": diffs,
           "method": "dropped-child-aware: candidate discharge hours with own ex-ante path < sell floor (0) are treated as "
                     "expected-rejected sell children; the candidate is re-solved on its path with discharge forbidden there",
           "ci_note": "daily net = cash at (impacted) prices - fee - ASSUMED wear 5 EUR/MWh; 7-day moving-block bootstrap, 1000 draws, 95 %, seed 0",
           "assumed": "price taker at N=0; linear own-impact slope PROXY at N=1000; no PRB; hourly blocks; ex-ante path as predictor of child rejection",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    (OUT / "xlinks_dropped_child_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    df = pd.concat({f"{w}|{a}|N={n}": v for (w, a, n), v in daily.items()}, axis=1)
    df.to_csv(OUT / "xlinks_dropped_child_sim_daily_net.csv", float_format="%.2f")
    plot(res)
    print(json.dumps(cis, indent=1))
    print(json.dumps(day_check, indent=1))
    print(json.dumps(diffs, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    keys = [("0", "PRIMARY_ext13_dca_minus_ext13", "ext13+dca - ext13, N=0"),
            ("0", "all6_dca_minus_all6", "all6+dca - all6, N=0"),
            ("0", "ext13_dca_minus_all6_dca", "ext13+dca - all6+dca, N=0"),
            ("0", "ext13_minus_all6", "ext13 - all6, N=0"),
            ("1000", "ext13_dca_minus_ext13", "ext13+dca - ext13, 1 GW")]
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    for wname, lab, col, off in (("previous_year", "2024-11 -> 2025-10 (previous year, primary)", "#E45756", -0.16),
                                 ("reference", "2025-11 -> 2026-10 (reference window, check)", "#4C78A8", 0.16)):
        for i, (n, key, _) in enumerate(keys):
            c = res["daily_net_ci"][wname][n][key]
            m, lo, hi = c["mean_diff"], c["ci_low"], c["ci_high"]
            ax.errorbar(m, i + off, xerr=[[m - lo], [hi - m]], fmt="o", color=col, capsize=3, label=lab if i == 0 else None)
    ax.axvline(0, color="k", lw=0.8)
    ax.set_yticks(range(len(keys)), [k[2] for k in keys])
    ax.set_xlabel("Difference in mean daily net, EUR/day per 1 MW (7-day block bootstrap 95 % CI)")
    ax.set_title("GridPilot v0.25.0 - dropped-child-aware Exclusive Links candidates (paper trading only)", fontsize=9)
    ax.legend(fontsize=8, loc="best")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "xlinks_dropped_child_sim.png", dpi=130)


if __name__ == "__main__":
    raise SystemExit(main())

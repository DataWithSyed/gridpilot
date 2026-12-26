#!/usr/bin/env python3
"""Three-year stability and walk-forward evaluation of the Exclusive Links + dropped-child-aware menu (v0.26.0).

Paper trading only: no orders, no exchange connectivity.

v0.22.0 expanded the Exclusive Links candidate menu (ext13) on the reference window 2025-11 -> 2026-10,
v0.24.0 re-tested it on the previous year 2024-11 -> 2025-10, and v0.25.0 added opt-in dropped-child-aware
replanning. This script adds the year before both, W1 2023-11-01 -> 2024-10-30, which no Exclusive Links
result has used, and evaluates the unchanged arms lock / all6 / all6+aware / ext13 / ext13+aware on all
three years, with a volatility-regime breakdown, pooled bootstrap CIs and a walk-forward arm choice.

Pre-declared before the run:
  PRIMARY   W1 (new year), N = 0 (price taker): ext13 + dropped-child-aware minus ext13, daily net EUR,
            7-day moving-block bootstrap 95 % CI
  stability N = 0: ext13+aware minus ext13, ext13+aware minus all6, ext13 minus all6, ext13+aware minus lock
            on each window and pooled over the three windows (within-window block bootstrap)
  secondary N = 1,000 MW impact-aware (linear slope PROXY fitted before each window): ext13+aware minus ext13
  breakdown N = 0: contrasts by tercile of the realised daily DA price spread (max - min), per window
  walk-forward choose among lock / all6 / all6+aware / ext13 / ext13+aware by mean daily net on earlier
            windows; score on the next window vs ext13 and vs the best arm of that window

    python packages/simulator/scripts/run_xlinks_multiyear_sim.py            # run + plot
    python packages/simulator/scripts/run_xlinks_multiyear_sim.py --plot-only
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
sys.path.insert(0, str(ROOT / "packages" / "simulator" / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from gridpilot_backtest.costs import SOURCED_COSTS  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_forecast.exclusive_links import resolve_candidates  # noqa: E402
from gridpilot_forecast.price_impact import per_unit_impact, residual_load_forecast, within_day_slope  # noqa: E402
from gridpilot_simulator.engine import SimConfig, run_simulation  # noqa: E402
from gridpilot_simulator.multiyear import (  # noqa: E402
    check_windows_disjoint, daily_price_spread, regime_breakdown, stratified_block_bootstrap_ci,
    tercile_labels, walk_forward_selection)
from gridpilot_simulator.scenarios import load_scenario  # noqa: E402
from run_fan_calibration_sim import DUMP, _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, END, START, WARMUP  # noqa: E402
from run_price_impact_sim import _daily, slope_proxy  # noqa: E402
from run_xlinks_oos_sim import DUMP as DUMP_PREV  # noqa: E402
from run_xlinks_oos_sim import OOS_END, OOS_START, prev_slope_proxy  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
DUMPS = ROOT / "packages" / "simulator" / "results" / "dumps"
DUMP_W1 = DUMPS / "ml_lag1res_raw_fans_w1.json"
W1_START, W1_END = "2023-11-01", "2024-10-30 23:00"
WINDOWS = {"w1_2023_24": (DUMP_W1, W1_START, W1_END),
           "w2_2024_25": (DUMP_PREV, OOS_START, OOS_END),
           "w3_2025_26": (DUMP, START, END)}
ORDER = list(WINDOWS)
PRE_DECLARED = {"primary": "W1 2023-11-01 -> 2024-10-30 (new year), N=0: ext13+dca minus ext13",
                "stability": ["N=0: ext13+dca minus ext13 per window and pooled",
                              "N=0: ext13+dca minus all6 per window and pooled",
                              "N=0: ext13 minus all6 per window and pooled",
                              "N=0: ext13+dca minus lock per window and pooled"],
                "secondary": ["N=1000 impact-aware: ext13+dca minus ext13 per window and pooled"],
                "breakdown": "N=0 contrasts by tercile of realised daily DA price spread (max - min), per window",
                "walk_forward": "select among lock/all6/all6+dca/ext13/ext13+dca on earlier windows, score next window"}
ARMS = {"lock": ("lock", False), "all6": ("all6", False), "all6_dca": ("all6", True),
        "ext13": ("ext13", False), "ext13_dca": ("ext13", True)}
FLEETS = {0: ("lock", "all6", "all6_dca", "ext13", "ext13_dca"), 1000: ("ext13", "ext13_dca")}
WF_ARMS = ("lock", "all6", "all6_dca", "ext13", "ext13_dca")
CONTRASTS = {"ext13_dca_minus_ext13": ("ext13_dca", "ext13"), "ext13_dca_minus_all6": ("ext13_dca", "all6"),
             "ext13_minus_all6": ("ext13", "all6"), "ext13_dca_minus_lock": ("ext13_dca", "lock"),
             "all6_dca_minus_all6": ("all6_dca", "all6"), "ext13_dca_minus_all6_dca": ("ext13_dca", "all6_dca")}


def _ci(a, b):
    return block_bootstrap_mean_diff_ci(a, b, block=7, n_boot=1000, alpha=0.05, seed=0)


def slope_before(start: str) -> dict:
    """Same within-day slope PROXY as v0.20.0, fitted only on data before start."""
    d = pd.read_csv(CACHE, parse_dates=["time_utc"]).set_index("time_utc")
    d.index = d.index.tz_convert("Europe/Berlin")
    rl = residual_load_forecast(d)
    pre = d.index < pd.Timestamp(start, tz="Europe/Berlin")
    est = within_day_slope(d.loc[pre, "price"], rl[pre])
    est["sample"] = f"{d.index[pre][0].date()} -> {d.index[pre][-1].date()} (before {start})"
    return est


def window_prices(start: str, end: str) -> pd.Series:
    d = pd.read_csv(CACHE, parse_dates=["time_utc"]).set_index("time_utc")["price"]
    d.index = d.index.tz_convert("Europe/Berlin")
    return d.loc[(d.index >= pd.Timestamp(start, tz="Europe/Berlin")) & (d.index <= pd.Timestamp(end, tz="Europe/Berlin"))]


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
            rows.append({"window": wname, "arm": arm, "menu": menu, "dropped_child_aware": dca, "fleet_mw": n, "k": k,
                         "net_eur": float(s["pnl"]["ml_net_eur"]), "net_eur_per_day": float(dn.mean()),
                         "n_days": int(len(dn)), "throughput_mwh": thr, "net_loss_days": int((dn < -1e-9).sum()),
                         "days_with_dropped_children": int(sum(1 for e in log if e.get("n_dropped_children"))),
                         "candidates_replanned": int(changed),
                         "chosen": dict(Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted").most_common())})
            print(f"{wname:11s} N={n:5d} {arm:9s} net {rows[-1]['net_eur']:9.0f} thr {thr:7.0f} "
                  f"replanned {changed} {time.time()-t0:.0f}s", flush=True)
            del s
            gc.collect()
    return rows, dnet


def analyse(rows, daily, spreads):
    labels = {w: tercile_labels(spreads[w]) for w in ORDER}
    cis = {}
    for w in ORDER:
        cis[w] = {"0": {name: _ci(daily[(w, a, 0)], daily[(w, b, 0)]) for name, (a, b) in CONTRASTS.items()},
                  "1000": {"ext13_dca_minus_ext13": _ci(daily[(w, "ext13_dca", 1000)], daily[(w, "ext13", 1000)])}}
    pooled = {"0": {}, "1000": {}}
    pooled_diffs = {}
    for name, (a, b) in CONTRASTS.items():
        dd = {w: daily[(w, a, 0)] - daily[(w, b, 0)] for w in ORDER}
        pooled_diffs[name] = dd
        pooled["0"][name] = stratified_block_bootstrap_ci(dd)
    dd1 = {w: daily[(w, "ext13_dca", 1000)] - daily[(w, "ext13", 1000)] for w in ORDER}
    pooled["1000"]["ext13_dca_minus_ext13"] = stratified_block_bootstrap_ci(dd1)
    regimes = {}
    for name in ("ext13_dca_minus_ext13", "ext13_dca_minus_all6", "ext13_minus_all6"):
        regimes[name] = {"pooled": regime_breakdown(pooled_diffs[name], labels)}
        for w in ORDER:
            regimes[name][w] = regime_breakdown({w: pooled_diffs[name][w]}, {w: labels[w]})
    wf_daily = {w: {a: daily[(w, a, 0)] for a in WF_ARMS} for w in ORDER}
    wf = walk_forward_selection(wf_daily, ORDER, WF_ARMS, baseline="ext13")
    for r in wf:
        t = r["test_window"]
        r["selected_minus_baseline_ci"] = _ci(daily[(t, r["selected"], 0)], daily[(t, "ext13", 0)])
    diffs = {}
    for name in ("ext13_dca_minus_ext13", "ext13_minus_all6", "ext13_dca_minus_all6"):
        a, b = CONTRASTS[name]
        diffs[name] = {}
        for w in ORDER:
            q = daily[(w, a, 0)] - daily[(w, b, 0)]
            diffs[name][w] = {"days_better": int((q > 1e-6).sum()), "days_worse": int((q < -1e-6).sum()),
                              "days_tied": int((q.abs() <= 1e-6).sum()),
                              "largest_gains": {str(d.date()): round(float(x), 2) for d, x in q.nlargest(3).items() if x > 1e-6},
                              "largest_losses": {str(d.date()): round(float(x), 2) for d, x in q.nsmallest(3).items() if x < -1e-6}}
    monthly = {}
    for name in ("ext13_dca_minus_ext13", "ext13_dca_minus_all6"):
        s = pd.concat([pooled_diffs[name][w] for w in ORDER])
        m = s.groupby(s.index.to_period("M")).mean()
        monthly[name] = {str(k): round(float(v), 3) for k, v in m.items()}
    spread_stats = {}
    for w in ORDER:
        px = window_prices(*WINDOWS[w][1:])
        neg_days = sum(1 for _, g in px.groupby(px.index.date) if (g < 0).any())
        spread_stats[w] = {"tercile_cuts_eur_mwh": [float(x) for x in spreads[w].quantile([1 / 3, 2 / 3])],
                           "median_spread_eur_mwh": float(spreads[w].median()),
                           "days_with_negative_hour": int(neg_days)}
    return {"daily_net_ci": cis, "pooled_ci": pooled, "regime_breakdown": regimes, "walk_forward": wf,
            "daily_differences": diffs, "monthly_mean_diff": monthly, "spread_stats": spread_stats,
            "regime_labels": labels}


def main() -> int:
    t0 = time.time()
    if "--plot-only" in sys.argv:
        plot(json.loads((OUT / "xlinks_multiyear_sim.json").read_text()))
        return 0
    for w, (d, _, _) in WINDOWS.items():
        if not Path(d).exists():
            print(f"missing {d}: ML fan dump for {w}", file=sys.stderr)
            return 2
    order = check_windows_disjoint({w: (s, e) for w, (_, s, e) in WINDOWS.items()})
    assert order == ORDER
    slopes = {"w1_2023_24": slope_before(W1_START), "w2_2024_25": prev_slope_proxy(), "w3_2025_26": slope_proxy()}
    rows, daily = [], {}
    for w, (dump, start, end) in WINDOWS.items():
        fans = _fans_from_summary(json.loads(Path(dump).read_text()))
        r, dn = run_window(w, fans, start, end, slopes[w])
        rows += r
        for key, v in dn.items():
            daily[(w,) + key] = v
        del fans
        gc.collect()
    spreads = {w: daily_price_spread(window_prices(s, e)) for w, (_, s, e) in WINDOWS.items()}
    for w in ORDER:
        spreads[w] = spreads[w].reindex(daily[(w, "lock", 0)].index)
    an = analyse(rows, daily, spreads)
    labels = an.pop("regime_labels")
    res = {"paper_trading_only": True, "no_real_orders": True,
           "windows": {w: [s, e] for w, (_, s, e) in WINDOWS.items()}, "pre_declared": PRE_DECLARED,
           "slope_proxy_linear": slopes, "arms": rows, **an,
           "method": "unchanged v0.25.0 arms; ex-ante ML lag1-res gate-closure fans replayed per window; "
                     "pooled CIs resample 7-day blocks within each window",
           "ci_note": "daily net = cash at (impacted) prices - fee - ASSUMED wear 5 EUR/MWh; 7-day moving-block bootstrap, 1000 draws, 95 %, seed 0",
           "assumed": "price taker at N=0; linear own-impact slope PROXY at N=1000; no PRB; hourly blocks; "
                      "regime labels use realised delivery-day prices (descriptive only)",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0", "elapsed_s": time.time() - t0}
    (OUT / "xlinks_multiyear_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    frames = []
    for w in ORDER:
        cols = {f"{w}|{a}|N={n}": daily[(w, a, n)] for n, arms in FLEETS.items() for a in arms}
        cols[f"{w}|spread_eur_mwh"] = spreads[w]
        f = pd.DataFrame(cols)
        f[f"{w}|regime"] = labels[w].reindex(f.index)
        frames.append(f)
    pd.concat(frames, axis=1).to_csv(OUT / "xlinks_multiyear_sim_daily_net.csv", float_format="%.2f")
    plot(res)
    print(json.dumps({"per_window": res["daily_net_ci"], "pooled": res["pooled_ci"]}, indent=1))
    print(json.dumps(res["walk_forward"], indent=1, default=str))
    print(json.dumps(res["daily_differences"], indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    keys = [("0", "ext13_dca_minus_ext13", "ext13+dca - ext13, N=0"),
            ("0", "ext13_dca_minus_all6", "ext13+dca - all6, N=0"),
            ("0", "ext13_minus_all6", "ext13 - all6, N=0"),
            ("0", "ext13_dca_minus_lock", "ext13+dca - lock, N=0"),
            ("1000", "ext13_dca_minus_ext13", "ext13+dca - ext13, 1 GW")]
    labs = {"w1_2023_24": "W1 2023-11 -> 2024-10 (new year, primary)", "w2_2024_25": "W2 2024-11 -> 2025-10",
            "w3_2025_26": "W3 2025-11 -> 2026-10", "pooled": "pooled, 3 years"}
    cols = {"w1_2023_24": "#54A24B", "w2_2024_25": "#E45756", "w3_2025_26": "#4C78A8", "pooled": "k"}
    fig, ax = plt.subplots(figsize=(8.8, 4.6))
    groups = ORDER + ["pooled"]
    for j, g in enumerate(groups):
        off = (j - 1.5) * 0.18
        src = res["pooled_ci"] if g == "pooled" else res["daily_net_ci"][g]
        for i, (n, key, _) in enumerate(keys):
            c = src[n][key]
            m, lo, hi = c["mean_diff"], c["ci_low"], c["ci_high"]
            ax.errorbar(m, i + off, xerr=[[m - lo], [hi - m]], fmt="o" if g != "pooled" else "D", color=cols[g],
                        capsize=3, ms=4, label=labs[g] if i == 0 else None)
    ax.axvline(0, color="k", lw=0.8)
    ax.set_yticks(range(len(keys)), [k[2] for k in keys])
    ax.set_xlabel("Difference in mean daily net, EUR/day per 1 MW (7-day block bootstrap 95 % CI)")
    ax.set_title("GridPilot v0.26.0 - three-year stability of Exclusive Links + dropped-child-aware (paper only)", fontsize=9)
    ax.legend(fontsize=7, loc="best")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "xlinks_multiyear_sim.png", dpi=130)


if __name__ == "__main__":
    raise SystemExit(main())

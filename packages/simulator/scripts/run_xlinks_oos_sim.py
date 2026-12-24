#!/usr/bin/env python3
"""Out-of-sample re-test of the Exclusive Links candidate menu on the previous year (v0.24.0).

Paper trading only: no orders, no exchange connectivity.

v0.22.0 expanded the Exclusive Links candidate generators (ext13) and reported, on the
2025-11-01 -> 2026-10-30 window, ext13 - all6 +1.89 [+1.44, +2.49] EUR/day as a price taker.
v0.23.0 then found that causal pruning of that menu loses money. This script replays the
unchanged menus lock / all6 / ext13 (and the attribution arms shift / quantile / vol) on the
*preceding* year 2024-11-01 -> 2025-10-30 with the same ML lag1-res gate-closure fans, the same
costs (ASSUMED wear 5 EUR/MWh), and the same selection rule, to see whether the gain repeats.

Pre-declared before the run:
  PRIMARY   N = 0 (price taker): ext13 minus all6, daily net EUR, 7-day block bootstrap 95 % CI
  secondary N = 0: ext13 minus lock, all6 minus lock; N = 1,000 MW impact-aware (linear slope
            PROXY, v0.20.0, estimated on data before the previous-year window): the same contrasts;
            attribution arms shift / quantile / vol minus all6 at N = 0.

    python packages/simulator/scripts/run_xlinks_oos_sim.py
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
from run_fan_calibration_sim import _fans_from_summary  # noqa: E402
from run_ml_forecast_sim import CACHE, WARMUP  # noqa: E402
from run_price_impact_sim import _daily  # noqa: E402

OUT = ROOT / "packages" / "simulator" / "benchmarks"
DUMP = ROOT / "packages" / "simulator" / "results" / "dumps" / "ml_lag1res_raw_fans_prev.json"
OOS_START, OOS_END = "2024-11-01", "2025-10-30 23:00"
PRE_DECLARED = {"primary": "N=0: ext13 minus all6",
                "secondary": ["N=0: ext13 minus lock", "N=0: all6 minus lock",
                               "N=1000 impact-aware: ext13 minus all6", "N=1000 impact-aware: ext13 minus lock",
                               "N=0 attribution: shift / quantile / vol minus all6"]}
ARMS = {0: ("lock", "all6", "ext13", "shift", "quantile", "vol"), 1000: ("lock", "all6", "ext13")}


def _ci(a, b):
    return block_bootstrap_mean_diff_ci(a, b, block=7, n_boot=1000, alpha=0.05, seed=0)


def prev_slope_proxy() -> dict:
    """Same within-day slope PROXY as v0.20.0, fitted only on data before the previous-year window."""
    from gridpilot_forecast.price_impact import residual_load_forecast, within_day_slope

    d = pd.read_csv(CACHE, parse_dates=["time_utc"]).set_index("time_utc")
    d.index = d.index.tz_convert("Europe/Berlin")
    rl = residual_load_forecast(d)
    pre = d.index < pd.Timestamp(OOS_START, tz="Europe/Berlin")
    est = within_day_slope(d.loc[pre, "price"], rl[pre])
    est["sample"] = f"{d.index[pre][0].date()} -> {d.index[pre][-1].date()} (before the previous-year window)"
    return est


def run_window(fans, start, end, sl):
    scen = load_scenario("historical", cache=CACHE, start=start, end=end, warmup_days=WARMUP)
    costs = replace(SOURCED_COSTS, degradation_eur_per_mwh=5.0)
    rows, dnet = [], {}
    t0 = time.time()
    for n, arms in ARMS.items():
        k = per_unit_impact(sl["slope_eur_mwh_per_mw"], n)
        for arm in arms:
            kw = {} if arm == "lock" else {"xlinks_candidates": resolve_candidates(arm), "spread_margin_mult": 1.0}
            cfg = SimConfig(costs=costs, policy="cost_aware" if arm == "lock" else "exclusive_links", project_soc=True,
                            forecast="precomputed", info_set="published", precomputed_fans=fans,
                            price_impact_eur_mwh_per_mw=k, impact_aware_planning=(n > 0), **kw)
            s = run_simulation(scen, cfg)
            act = s["actions"]
            thr = float(act["grid_in_mwh"].sum() + act["grid_out_mwh"].sum())
            log = (s.get("exclusive_links") or {}).get("log") or []
            oc = Counter(e.get("outcome") for e in log)
            chosen = Counter(e.get("chosen") for e in log if e.get("outcome") == "accepted")
            dn = _daily(s, costs)
            dnet[(arm, n)] = dn
            r = {"arm": arm, "fleet_mw": n, "k": k, "net_eur": float(s["pnl"]["ml_net_eur"]),
                 "net_eur_per_day": float(dn.mean()), "throughput_mwh": thr,
                 "net_loss_days": int((dn < -1e-9).sum()), "outcomes": dict(oc),
                 "chosen": dict(chosen.most_common())}
            rows.append(r)
            print(f"N={n:5d} {arm:9s} net {r['net_eur']:9.0f} thr {thr:7.0f} {dict(chosen.most_common(5))} "
                  f"{time.time()-t0:.0f}s", flush=True)
            del s
            gc.collect()
    cis = {"0": {"PRIMARY_ext13_minus_all6": _ci(dnet[("ext13", 0)], dnet[("all6", 0)]),
                 "ext13_minus_lock": _ci(dnet[("ext13", 0)], dnet[("lock", 0)]),
                 "all6_minus_lock": _ci(dnet[("all6", 0)], dnet[("lock", 0)]),
                 **{f"{a}_minus_all6": _ci(dnet[(a, 0)], dnet[("all6", 0)]) for a in ("shift", "quantile", "vol")}},
           "1000": {"ext13_minus_all6": _ci(dnet[("ext13", 1000)], dnet[("all6", 1000)]),
                    "ext13_minus_lock": _ci(dnet[("ext13", 1000)], dnet[("lock", 1000)]),
                    "all6_minus_lock": _ci(dnet[("all6", 1000)], dnet[("lock", 1000)])}}
    return rows, cis, dnet


def main() -> int:
    t0 = time.time()
    if not DUMP.exists():
        print(f"missing {DUMP}: ML fans for the previous-year window", file=sys.stderr)
        return 2
    sl = prev_slope_proxy()
    fans = _fans_from_summary(json.loads(DUMP.read_text()))
    rows, cis, dnet = run_window(fans, OOS_START, OOS_END, sl)
    ref = json.loads((OUT / "xlinks_candidates_sim.json").read_text())
    res = {"paper_trading_only": True, "no_real_orders": True, "window": [OOS_START, OOS_END],
           "reference_window": ref["window"], "pre_declared": PRE_DECLARED,
           "slope_proxy_linear": sl, "arms": rows, "daily_net_ci": cis,
           "reference_daily_net_ci": ref["daily_net_ci"],
           "reference_arms": [{k: r[k] for k in ("arm", "fleet_mw", "net_eur")} for r in ref["arms"]],
           "ci_note": "daily net = cash at (impacted) prices - fee - ASSUMED wear 5 EUR/MWh; 7-day moving-block bootstrap, 1000 draws, 95 %, seed 0",
           "assumed": "price taker at N=0; linear own-impact slope PROXY at N=1000; no PRB; hourly blocks; menus unchanged from v0.22.0",
           "attribution": "Energy-Charts / SMARD - CC BY 4.0"}
    (OUT / "xlinks_oos_sim.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    pd.DataFrame({f"{a}|N={n}": v for (a, n), v in dnet.items()}).to_csv(OUT / "xlinks_oos_sim_daily_net.csv",
                                                                         float_format="%.2f")
    plot(res)
    print(json.dumps(cis, indent=1))
    print(f"done {time.time() - t0:.0f}s")
    return 0


def plot(res: dict) -> None:
    def get(cis, n, key):
        c = cis[str(n)][key]
        if isinstance(c, dict):
            m = c.get("mean_diff", c.get("mean"))
            lo = c.get("lo", c.get("ci_low"))
            hi = c.get("hi", c.get("ci_high"))
            return m, lo, hi
        return c[0], c[1], c[2]

    keys = [(0, "PRIMARY_ext13_minus_all6", "ext13 - all6, N=0"),
            (0, "ext13_minus_lock", "ext13 - lock, N=0"),
            (0, "all6_minus_lock", "all6 - lock, N=0"),
            (1000, "ext13_minus_all6", "ext13 - all6, 1 GW"),
            (1000, "ext13_minus_lock", "ext13 - lock, 1 GW")]
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    for j, (cis, lab, col, off) in enumerate(((res["reference_daily_net_ci"], "2025-11 -> 2026-10 (in-sample window)", "#BAB0AC", -0.16),
                                             (res["daily_net_ci"], "2024-11 -> 2025-10 (previous year, out of sample)", "#E45756", 0.16))):
        for i, (n, key, _) in enumerate(keys):
            m, lo, hi = get(cis, n, key)
            ax.errorbar(m, i + off, xerr=[[m - lo], [hi - m]], fmt="o", color=col, capsize=3, label=lab if i == 0 else None)
    ax.axvline(0, color="k", lw=0.8)
    ax.set_yticks(range(len(keys)), [k[2] for k in keys])
    ax.set_xlabel("Difference in mean daily net, EUR/day per 1 MW (7-day block bootstrap 95 % CI)")
    ax.set_title("GridPilot v0.24.0 - Exclusive Links candidate menu, previous-year re-test (paper trading only)", fontsize=9)
    ax.legend(fontsize=8, loc="lower right")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "xlinks_oos_sim.png", dpi=130)


if __name__ == "__main__":
    raise SystemExit(main())

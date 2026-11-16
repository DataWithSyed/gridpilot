#!/usr/bin/env python3
"""Degradation-aware dispatch: sweep the LP wear addend with SoH fed back (paper only).

Window 2025-11-01 → 2026-10-30 (Europe/Berlin), causal 90-day hour-of-day climatology
P50, locked cost-aware daily LP settled at realised DA prices (the published
``schedule`` policy), sourced fee preset (ECC 0.015 €/MWh) for cash. For each wear addend
w the year is re-run at usable energy × SoH for SoH ∈ {1.0, 0.9, 0.8, 0.7}; a fade model
calibrated on NREL's 15-year / ~1 cycle-per-day lifetime turns cycling into SoH, and the
15-year NPV of *market* cash (wear is not a cash flow; it shows up as lost capacity) is
compared across w. The price year is repeated for later years (ASSUMED, no price outlook).
"""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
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
from gridpilot_core.battery import BatteryConfig, BatteryState  # noqa: E402
from gridpilot_forecast.bid_curves import rolling_hod_quantiles, settle_locked_schedule  # noqa: E402
from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs  # noqa: E402
from gridpilot_forecast.degradation import (  # noqa: E402
    FadeModel,
    cabinet_cost_eur_per_kwh,
    lifecycle,
    physics_wear_addend,
)
from gridpilot_forecast.fundamentals import load_fundamentals  # noqa: E402
from run_gate_closure_bidding import LOOKBACK_DAYS, _day_slice, _days, _to_berlin  # noqa: E402

START, END = "2025-11-01", "2026-10-30"
SOH_GRID = (1.0, 0.9, 0.8, 0.7)
HORIZON, WACC = 15, 0.07  # NREL lifetime; ASSUMED real discount rate


def year_run(days_px, p50s, battery: BatteryConfig, costs, wear: float) -> tuple[pd.Series, float]:
    """One window year: lock the cost-aware P50 plan at addend ``wear``; market cash net of fee only."""
    lp_costs = replace(costs, degradation_eur_per_mwh=float(wear))
    soc = battery.initial_soc
    daily, thru = {}, 0.0
    for day, px in days_px:
        plan = solve_day_lp_with_costs(p50s[day], battery, BatteryState(soc=soc), lp_costs)
        act = settle_locked_schedule(plan, px, battery, soc)
        gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
        p = act["price"].to_numpy()
        daily[day] = float(np.sum(p * (gout - gin)) - costs.fee_eur_per_mwh * np.sum(gin + gout)
                           - costs.slippage_eur_per_mwh * np.sum(gin + gout))
        thru += float(np.sum(gin + gout))
        soc = float(act["soc"].iloc[-1])
    return pd.Series(daily, dtype=float), thru


def run(*, wears=None, out_dir: Path | None = None, start: str = START, end: str = END) -> dict:
    costs = get_cost_preset("sourced")
    base = BatteryConfig()
    cab = cabinet_cost_eur_per_kwh()
    fades = {s: FadeModel.from_lifetime(cycle_share=s) for s in (0.25, 0.5, 0.75)}
    phys = {s: physics_wear_addend(f, cab) for s, f in fades.items()}
    wears = list(wears) if wears is not None else sorted({0.0, 0.5, 1.0, round(phys[0.5], 2), 2.5, 5.0, 7.5, 10.0, 15.0, 20.0})
    raw = load_fundamentals(ROOT / "data" / "cache" / "de_lu_hourly.csv.gz")
    prices = _to_berlin(raw["price"])
    del raw
    gc.collect()
    days_px, p50s = [], {}
    for day in _days(prices, start, end):
        px = _day_slice(prices, day)
        if px.empty:
            continue
        hist = prices[prices.index < px.index[0]]
        p50s[day] = rolling_hod_quantiles(hist, px.index, lookback_days=LOOKBACK_DAYS, quantiles=(0.5,))[0.5]
        days_px.append((day, px))
    n_hours = int(sum(len(px) for _, px in days_px))
    t0 = time.time()
    grid, daily_y1 = {}, {}
    for w in wears:
        for s in SOH_GRID:
            bat = replace(base, energy_mwh=base.energy_mwh * s)
            ser, thru = year_run(days_px, p50s, bat, costs, w)
            efc = thru / (2.0 * bat.energy_mwh)
            grid[(w, s)] = {"cash_eur": float(ser.sum()), "throughput_mwh": thru, "efc": efc}
            if s == 1.0:
                daily_y1[w] = ser
        print(f"  wear {w:5.2f}: y1 cash {grid[(w, 1.0)]['cash_eur']:9.0f}  EFC {grid[(w, 1.0)]['efc']:6.1f}"
              f"  {time.time()-t0:.0f}s", flush=True)
        gc.collect()

    life = {}
    for share, fade in fades.items():
        for w in wears:
            life[(share, w)] = lifecycle(SOH_GRID, [grid[(w, s)]["cash_eur"] for s in SOH_GRID],
                                         [grid[(w, s)]["efc"] for s in SOH_GRID], fade,
                                         horizon_years=HORIZON, discount_rate=WACC)
    best = {share: max(wears, key=lambda w: life[(share, w)]["npv_eur"]) for share in fades}
    w_pub = 5.0
    cis = {}
    for w in wears:
        if w != w_pub:
            cis[f"wear_{w:g}_minus_wear_5"] = block_bootstrap_mean_diff_ci(
                daily_y1[w], daily_y1[w_pub], block=7, n_boot=400, alpha=0.10, seed=0)
    res = {
        "paper_trading_only": True,
        "window": {"start": start, "end": end, "n_days": len(days_px), "n_hours": n_hours},
        "policy": "locked cost-aware LP on causal 90-day hour-of-day climatology P50 (published 'schedule'), settled at realised DA",
        "cash_definition": "market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear is NOT deducted (it appears as lost capacity)",
        "battery": {"power_mw": base.power_mw, "energy_mwh": base.energy_mwh, "eta_c": base.eta_charge,
                    "eta_d": base.eta_discharge, "soc_min": base.soc_min, "soc_max": base.soc_max},
        "sources": {
            "nrel": "Cole, Ramasamy & Turan 2025, NREL/TP-6A40-93281: cabinets 210 $/kWh (2024), mid index 0.92 (2026), 15-y life at ~1 cycle/day",
            "ecb_usd_per_eur_2024": 1.0824,
        },
        "assumed": {"eol_soh": 0.8, "cycle_share_base": 0.5, "cycle_share_sensitivity": [0.25, 0.75],
                    "discount_rate_real": WACC, "horizon_years": HORIZON, "price_year_repeated": True,
                    "soh_grid": list(SOH_GRID), "no_augmentation": True, "linear_fade": True},
        "cabinet_eur_per_kwh_2026": cab,
        "fade_models": {str(s): f.__dict__ for s, f in fades.items()},
        "physics_wear_addend_eur_per_mwh_side": {str(s): v for s, v in phys.items()},
        "wears": wears,
        "grid": {f"{w:g}|{s:g}": v for (w, s), v in grid.items()},
        "lifecycle": {f"{share:g}|{w:g}": {k: v for k, v in r.items() if k != "years"} for (share, w), r in life.items()},
        "lifecycle_years_base": {f"{w:g}": life[(0.5, w)]["years"] for w in wears},
        "npv_optimal_wear": {str(k): v for k, v in best.items()},
        "bootstrap_year1_daily_cash_vs_wear5": cis,
        "published_lock_reproduction_eur": (grid[(5.0, 1.0)]["cash_eur"] - 5.0 * grid[(5.0, 1.0)]["throughput_mwh"]
                                            if (5.0, 1.0) in grid else None),
        "elapsed_s": time.time() - t0,
    }
    out = Path(out_dir or (ROOT / "results"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "degradation_sweep.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    _figure(res, out / "degradation_sweep.png")
    md = _render(res)
    (out / "DEGRADATION_SWEEP.md").write_text(md, encoding="utf-8")
    print(md)
    return res


def _figure(r: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    w = np.array(r["wears"], float)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for share, ls in (("0.25", ":"), ("0.5", "-"), ("0.75", "--")):
        npv = [r["lifecycle"][f"{share}|{x:g}"]["npv_eur"] / 1e3 for x in w]
        ax[0].plot(w, npv, ls, marker="o", label=f"cycle share {float(share):.0%}")
    ph = r["physics_wear_addend_eur_per_mwh_side"]["0.5"]
    for a in ax:
        a.axvline(5.0, color="grey", lw=0.8, ls="--")
        a.axvline(ph, color="tab:green", lw=0.8, ls="--")
    ax[0].set_xlabel("LP wear addend, €/MWh per side"); ax[0].set_ylabel("15-y NPV of market cash, k€")
    ax[0].set_title("Lifecycle NPV (SoH fed back; grey = preset 5, green = physics)", fontsize=9)
    ax[0].legend(fontsize=8); ax[0].grid(alpha=0.3)
    efc = [r["grid"][f"{x:g}|1"]["efc"] for x in w]
    soh = [100 * r["lifecycle"][f"0.5|{x:g}"]["soh_end"] for x in w]
    ax[1].plot(w, efc, "o-", color="tab:blue"); ax[1].axhline(365, color="tab:blue", lw=0.6, ls=":")
    ax[1].set_xlabel("LP wear addend, €/MWh per side"); ax[1].set_ylabel("year-1 EFC (dotted: NREL ~1/day)", color="tab:blue")
    b = ax[1].twinx(); b.plot(w, soh, "s-", color="tab:red"); b.set_ylabel("SoH after 15 y, % (base)", color="tab:red")
    ax[1].set_title("Cycling vs end-of-horizon SoH", fontsize=9); ax[1].grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def _render(r: dict) -> str:
    rows = []
    for w in r["wears"]:
        g = r["grid"][f"{w:g}|1"]
        lb = r["lifecycle"][f"0.5|{w:g}"]
        l25 = r["lifecycle"][f"0.25|{w:g}"]
        l75 = r["lifecycle"][f"0.75|{w:g}"]
        eol = lb["first_year_below_eol"] or f">{r['assumed']['horizon_years']}"
        rows.append(f"| {w:g} | {g['cash_eur']:,.0f} | {g['efc']:.0f} | {lb['soh_end']*100:.1f} | {eol} | "
                    f"{lb['npv_eur']:,.0f} | {l25['npv_eur']:,.0f} | {l75['npv_eur']:,.0f} |")
    ph = r["physics_wear_addend_eur_per_mwh_side"]
    b = r["bootstrap_year1_daily_cash_vs_wear5"]
    ci_lines = "\n".join(
        f"- {k}: {v['mean_diff']:+.2f} €/day, 90% CI [{v['ci_low']:.2f}, {v['ci_high']:.2f}]" for k, v in b.items()
        if v.get("mean_diff") is not None)
    return f"""# Degradation-aware dispatch: wear-addend sweep with SoH feedback (paper only)

Window {r['window']['start']} → {r['window']['end']} ({r['window']['n_days']} days, {r['window']['n_hours']} h). Policy: {r['policy']}.
Cash: {r['cash_definition']}. Battery 1 MW / 2 MWh. Cabinet replacement value {r['cabinet_eur_per_kwh_2026']:.1f} €/kWh (NREL 2025 update, 2026 mid; ECB 2024 FX).
Physics wear addend (replacement value of cycle fade, per side): {ph['0.25']:.2f} / **{ph['0.5']:.2f}** / {ph['0.75']:.2f} €/MWh for cycle share 25 / **50** / 75 % (ASSUMED split).
Lifecycle: {r['assumed']['horizon_years']} years, real discount {r['assumed']['discount_rate_real']:.0%}, price year repeated, no augmentation, EoL 80 % SoH.

| LP wear addend (€/MWh per side) | Year-1 market cash (€) | Year-1 EFC | SoH after 15 y, base (%) | First year < 80 % | 15-y NPV base (€) | NPV cycle share 25 % | NPV cycle share 75 % |
|---|---|---|---|---|---|---|---|
{chr(10).join(rows)}

NPV-optimal addend (on this grid): cycle share 25 % → {r['npv_optimal_wear']['0.25']:g}; 50 % → **{r['npv_optimal_wear']['0.5']:g}**; 75 % → {r['npv_optimal_wear']['0.75']:g} €/MWh (published preset: 5).

Check: addend 5 cash minus 5 €/MWh × throughput = {r['published_lock_reproduction_eur']:,.0f} € (published climatology lock with sourced preset: 60,379 €).

![degradation sweep](degradation_sweep.png)

Year-1 daily market cash vs the published addend 5 (7-day block bootstrap, 400 draws):
{ci_lines}
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--wears", type=float, nargs="*", default=None)
    a = ap.parse_args(argv)
    run(wears=a.wears)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

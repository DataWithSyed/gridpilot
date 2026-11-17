#!/usr/bin/env python3
"""Warranty EFC cap as an explicit LP constraint (paper only).

Same window, fan, LP and fees as ``run_degradation_sweep.py``: 2025-11-01 → 2026-10-30
(Europe/Berlin), causal 90-day hour-of-day climatology P50, locked cost-aware daily LP
settled at realised DA, sourced fee preset (ECC 0.015 €/MWh) for cash. Instead of a
large wear addend standing in for the warranty, the LP keeps the NREL-derived physics
addend (1.63 €/MWh per side) and gets a hard daily throughput constraint from a causal
annual EFC budget (365 EFC/yr, ASSUMED warranty figure). Each policy is re-run at
SoH 1.0/0.9/0.8/0.7 and carried through the same 15-y lifecycle as the sweep, so the
15-y NPV is comparable with the addend-10 proxy (559,153 €).

A hindsight arm (constant addend bisected on this window to land on 365 EFC) is
reported as an in-sample reference only.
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
    EfcBudget,
    FadeModel,
    cabinet_cost_eur_per_kwh,
    lifecycle,
    physics_wear_addend,
)
from gridpilot_forecast.fundamentals import load_fundamentals  # noqa: E402
from run_degradation_sweep import HORIZON, SOH_GRID, WACC, year_run  # noqa: E402
from run_gate_closure_bidding import LOOKBACK_DAYS, _day_slice, _days, _to_berlin  # noqa: E402

START, END = "2025-11-01", "2026-10-30"
ANNUAL_EFC = 365.0  # ASSUMED warranty throughput budget (~1 EFC/day, NREL lifetime basis)
DAILY_MAX_EFC = 2.0  # ASSUMED warranty daily limit
PROXY_WEAR = 10.0
PROXY_NPV_PUBLISHED = 559_153.0


def year_run_capped(days_px, p50s, battery: BatteryConfig, costs, wear: float, budget: EfcBudget | None):
    """One window year at addend ``wear`` with an optional causal EFC budget.

    Returns (daily market cash net of fee, total throughput MWh, daily EFC series).
    With ``budget=None`` this equals ``run_degradation_sweep.year_run``.
    """
    soc = battery.initial_soc
    daily, efc_d, thru = {}, {}, 0.0
    for day, px in days_px:
        extra = budget.extra_wear_eur_per_mwh() if budget is not None else 0.0
        cap = budget.allowance_efc() * 2.0 * battery.energy_mwh if budget is not None else None
        lp_costs = replace(costs, degradation_eur_per_mwh=float(wear) + extra)
        plan = solve_day_lp_with_costs(p50s[day], battery, BatteryState(soc=soc), lp_costs, max_throughput_mwh=cap)
        act = settle_locked_schedule(plan, px, battery, soc)
        gin, gout = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
        p = act["price"].to_numpy()
        tday = float(np.sum(gin + gout))
        daily[day] = float(np.sum(p * (gout - gin)) - (costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh) * tday)
        e = tday / (2.0 * battery.energy_mwh)
        efc_d[day] = e
        if budget is not None:
            budget.record(e)
        thru += tday
        soc = float(act["soc"].iloc[-1])
    return pd.Series(daily, dtype=float), thru, pd.Series(efc_d, dtype=float)


def _load(start: str, end: str):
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
    return days_px, p50s


def run(*, out_dir: Path | None = None, start: str = START, end: str = END) -> dict:
    costs = get_cost_preset("sourced")
    base = BatteryConfig()
    cab = cabinet_cost_eur_per_kwh()
    fades = {s: FadeModel.from_lifetime(cycle_share=s) for s in (0.25, 0.5, 0.75)}
    phys = round(physics_wear_addend(fades[0.5], cab), 2)
    days_px, p50s = _load(start, end)
    n_days, n_hours = len(days_px), int(sum(len(px) for _, px in days_px))
    t0 = time.time()

    def mk(mode, **kw):
        return lambda: EfcBudget(annual_efc=ANNUAL_EFC, mode=mode, daily_max_efc=DAILY_MAX_EFC, **kw)

    policies = {
        "proxy_addend10": (PROXY_WEAR, None, "addend 10, no cap (published proxy)"),
        "physics_uncapped": (phys, None, "addend 1.63, no cap (breaks a 365 EFC/yr warranty)"),
        "physics_flat_cap": (phys, mk("flat"), "addend 1.63 + flat 1 EFC/day cap (unused lost)"),
        "physics_bank_cap": (phys, mk("bank"), "addend 1.63 + banked 365 EFC/yr budget, ≤2 EFC/day"),
    }
    for lam in (5.0, 10.0, 20.0):
        policies[f"physics_shadow_{lam:g}"] = (
            phys, mk("shadow", lambda_max=lam, bank_ref_efc=30.0),
            f"addend 1.63 + banked budget + adaptive shadow addend ≤{lam:g} (bank ref 30 EFC)")

    # Hindsight reference: constant addend bisected on this window so year-1 EFC ≈ 365.
    lo, hi = 5.0, 15.0
    for _ in range(9):
        mid = 0.5 * (lo + hi)
        _, thr = year_run(days_px, p50s, base, costs, mid)
        if thr / (2 * base.energy_mwh) > ANNUAL_EFC:
            lo = mid
        else:
            hi = mid
    w_hind = round(hi, 3)
    policies["hindsight_addend_365"] = (w_hind, None, f"constant addend {w_hind:g} tuned IN-SAMPLE to 365 EFC (hindsight)")
    print(f"  hindsight addend {w_hind}  {time.time()-t0:.0f}s", flush=True)

    grid, daily_y1, efc_y1 = {}, {}, {}
    for name, (w, budget_f, _) in policies.items():
        for s in SOH_GRID:
            bat = replace(base, energy_mwh=base.energy_mwh * s)
            ser, thru, efc = year_run_capped(days_px, p50s, bat, costs, w, budget_f() if budget_f else None)
            grid[(name, s)] = {"cash_eur": float(ser.sum()), "throughput_mwh": thru, "efc": float(efc.sum()),
                               "max_daily_efc": float(efc.max()), "days_at_daily_max": int((efc >= DAILY_MAX_EFC - 1e-6).sum())}
            if s == 1.0:
                daily_y1[name], efc_y1[name] = ser, efc
        g = grid[(name, 1.0)]
        print(f"  {name:22s} y1 cash {g['cash_eur']:9.0f}  EFC {g['efc']:6.1f}  {time.time()-t0:.0f}s", flush=True)
        gc.collect()

    life = {}
    for share, fade in fades.items():
        for name in policies:
            life[(share, name)] = lifecycle(SOH_GRID, [grid[(name, s)]["cash_eur"] for s in SOH_GRID],
                                            [grid[(name, s)]["efc"] for s in SOH_GRID], fade,
                                            horizon_years=HORIZON, discount_rate=WACC)
    cis = {f"{n}_minus_proxy_addend10": block_bootstrap_mean_diff_ci(daily_y1[n], daily_y1["proxy_addend10"],
                                                                      block=7, n_boot=400, alpha=0.10, seed=0)
           for n in policies if n != "proxy_addend10"}
    warranty_ok = {n: bool(all(life[(0.5, n)]["years"][i]["efc"] <= ANNUAL_EFC + 0.5 for i in range(HORIZON)))
                   for n in policies}
    res = {
        "paper_trading_only": True,
        "window": {"start": start, "end": end, "n_days": n_days, "n_hours": n_hours},
        "policy": "locked cost-aware LP on causal 90-day hour-of-day climatology P50, settled at realised DA",
        "cash_definition": "market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear not deducted",
        "physics_wear_addend_eur_per_mwh_side": phys,
        "assumed": {"annual_efc_budget": ANNUAL_EFC, "daily_max_efc": DAILY_MAX_EFC, "bank_ref_efc": 30.0,
                    "shadow_lambda_max_grid": [5.0, 10.0, 20.0], "budget_resets": "never (pro-rata accrual over the year)",
                    "efc_convention": "throughput / (2 x usable energy at current SoH)",
                    "eol_soh": 0.8, "discount_rate_real": WACC, "horizon_years": HORIZON, "price_year_repeated": True},
        "hindsight_addend_for_365_efc": w_hind,
        "policies": {n: {"wear": w, "label": lab} for n, (w, _, lab) in policies.items()},
        "grid": {f"{n}|{s:g}": v for (n, s), v in grid.items()},
        "lifecycle": {f"{share:g}|{n}": {k: v for k, v in r.items() if k != "years"} for (share, n), r in life.items()},
        "lifecycle_years_base": {n: life[(0.5, n)]["years"] for n in policies},
        "warranty_365_every_year_base": warranty_ok,
        "bootstrap_year1_daily_cash_vs_proxy10": cis,
        "proxy_reproduces_published_npv": abs(life[(0.5, "proxy_addend10")]["npv_eur"] - PROXY_NPV_PUBLISHED) < 1.0,
        "elapsed_s": time.time() - t0,
    }
    out = Path(out_dir or (ROOT / "results"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "efc_cap.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    _figure(res, efc_y1, out / "efc_cap.png")
    md = _render(res)
    (out / "EFC_CAP.md").write_text(md, encoding="utf-8")
    print(md)
    return res


def _figure(r: dict, efc_y1: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = list(r["policies"])
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
    npv = [r["lifecycle"][f"0.5|{n}"]["npv_eur"] / 1e3 for n in names]
    cols = ["tab:grey" if n == "proxy_addend10" else ("tab:orange" if n.startswith("hindsight") or n == "physics_uncapped"
            else "tab:blue") for n in names]
    ax[0].barh(names, npv, color=cols)
    ax[0].axvline(r["lifecycle"]["0.5|proxy_addend10"]["npv_eur"] / 1e3, color="k", lw=0.8, ls="--")
    lo = min(npv) - 15
    ax[0].set_xlim(lo, max(npv) + 10)
    for i, v in enumerate(npv):
        ax[0].text(v + 1, i, f"{v:,.1f}", va="center", fontsize=8)
    ax[0].set_xlabel("15-y NPV of market cash, k€ (base fade, SoH fed back)")
    ax[0].set_title("Orange = breaks warranty or uses hindsight", fontsize=9)
    ax[0].invert_yaxis()
    for n in ("proxy_addend10", "physics_flat_cap", "physics_bank_cap", "physics_shadow_10"):
        ax[1].plot(np.cumsum(efc_y1[n].to_numpy()), label=n)
    ax[1].plot(np.arange(1, len(efc_y1["proxy_addend10"]) + 1) * 1.0, "k:", lw=0.8, label="365/yr pro rata")
    ax[1].set_xlabel("day of window"); ax[1].set_ylabel("cumulative EFC (year 1, SoH 1.0)")
    ax[1].legend(fontsize=8); ax[1].grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def _render(r: dict) -> str:
    rows = []
    for n, meta in r["policies"].items():
        g = r["grid"][f"{n}|1"]
        lb = r["lifecycle"][f"0.5|{n}"]
        rows.append(f"| `{n}` | {meta['label']} | {g['cash_eur']:,.0f} | {g['efc']:.0f} | {g['max_daily_efc']:.2f} | "
                    f"{'yes' if r['warranty_365_every_year_base'][n] else 'no'} | {lb['soh_end']*100:.1f} | {lb['npv_eur']:,.0f} | "
                    f"{r['lifecycle'][f'0.25|{n}']['npv_eur']:,.0f} | {r['lifecycle'][f'0.75|{n}']['npv_eur']:,.0f} |")
    ci = "\n".join(f"- {k}: {v['mean_diff']:+.2f} €/day, 90% CI [{v['ci_low']:.2f}, {v['ci_high']:.2f}]"
                   for k, v in r["bootstrap_year1_daily_cash_vs_proxy10"].items() if v.get("mean_diff") is not None)
    return f"""# Warranty EFC cap as an explicit LP constraint (paper only)

Window {r['window']['start']} → {r['window']['end']} ({r['window']['n_days']} days, {r['window']['n_hours']} h). Policy: {r['policy']}.
Cash: {r['cash_definition']}. Battery 1 MW / 2 MWh. Physics wear addend {r['physics_wear_addend_eur_per_mwh_side']:.2f} €/MWh per side.
ASSUMED warranty: {r['assumed']['annual_efc_budget']:.0f} EFC/yr, at most {r['assumed']['daily_max_efc']:g} EFC/day; budget accrues pro rata, causal (no look-ahead) except the hindsight row.
Lifecycle as in DEGRADATION_SWEEP.md: 15 y, 7 % real, price year repeated, SoH 1.0/0.9/0.8/0.7 re-runs, EoL 80 %.

| Policy | Description | Year-1 market cash (€) | Year-1 EFC | Max EFC/day | ≤365 EFC every year | SoH after 15 y (%) | 15-y NPV base (€) | NPV cycle share 25 % | NPV cycle share 75 % |
|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(rows)}

Proxy row reproduces the published addend-10 NPV (559,153 €): **{r['proxy_reproduces_published_npv']}**. Hindsight addend that lands on 365 EFC in-sample: {r['hindsight_addend_for_365_efc']:g} €/MWh.

![EFC cap](efc_cap.png)

Year-1 daily market cash vs the addend-10 proxy (7-day block bootstrap, 400 draws):
{ci}
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.parse_args(argv)
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

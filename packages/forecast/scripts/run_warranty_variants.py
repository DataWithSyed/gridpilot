#!/usr/bin/env python3
"""Warranty contract variants for the EFC budget: nameplate-throughput basis and annual reset (paper only).

v0.8.0/v0.9.0 counted the warranty as EFC of the *current* usable energy,
(grid_in + grid_out) / (2 x energy_now), with one cumulative bank that never resets. Real
warranties are written in different ways. Two stylised alternatives (ASSUMED contract forms,
not taken from a specific vendor's terms) are tested here:

* ``nameplate_discharge``: the budget is discharged MWh against *nameplate* energy
  (365 x 2 MWh delivered per year). It ignores charging losses and does not shrink as the battery fades.
* ``annual``: the allowance is per warranty year (aligned with commissioning on 1 Nov); unused
  EFC are lost at each anniversary, and the shadow addend sees an empty bank on day 1 of each year.

Part A (lifecycle, same as v0.8.0): window 2025-11-01 → 2026-10-30, SoH re-runs 1.0/0.9/0.8/0.7,
15-y NPV at 7 % real with the price year repeated. bank and shadow λ_max=5 under both bases.
The ``efc`` rows must reproduce v0.8.0 (bank 559,215 €, shadow ≤5 568,009 €).

Part B (continuous path): the three Energy-Charts years 2023-11-01 → 2026-10-30 run back to back
(1,093 trading days; 31 Oct is outside every window). SoC carries over and SoH is updated at each anniversary from the base fade model,
so a policy's cycling feeds into the next year's usable energy. bank and shadow 5 × reset
{none, annual} × basis {efc, nameplate_discharge}.

Everything else as ``run_efc_cap.py``: causal 90-day hour-of-day climatology P50, locked
cost-aware LP settled at realised DA, sourced fee (ECC 0.015 €/MWh), physics addend 1.63 €/MWh per
side, ≤ 2 units/day (ASSUMED), bank ref 30.

    python packages/forecast/scripts/run_warranty_variants.py    # ~1-2 min, single core, < 1 GB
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
for extra in (PKG / "packages" / "forecast" / "src", PKG / "packages" / "core" / "src",
              PKG / "packages" / "backtest" / "src", PKG / "packages" / "risk" / "src", ROOT / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from gridpilot_backtest.costs import get_cost_preset  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_core.battery import BatteryConfig, BatteryState  # noqa: E402
from gridpilot_forecast.bid_curves import settle_locked_schedule  # noqa: E402
from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs  # noqa: E402
from gridpilot_forecast.degradation import (  # noqa: E402
    EfcBudget,
    FadeModel,
    cabinet_cost_eur_per_kwh,
    lifecycle,
    lp_caps,
    physics_wear_addend,
    warranty_units,
)
from run_degradation_sweep import HORIZON, SOH_GRID, WACC  # noqa: E402
from run_efc_cap import ANNUAL_EFC, DAILY_MAX_EFC, _load  # noqa: E402

WINDOWS = {"W1": ("2023-11-01", "2024-10-30"), "W2": ("2024-11-01", "2025-10-30"), "W3": ("2025-11-01", "2026-10-30")}
POLICIES = {"bank": dict(mode="bank"), "shadow_5": dict(mode="shadow", lambda_max=5.0, bank_ref_efc=30.0)}
BASES = ("efc", "nameplate_discharge")
RESETS = ("none", "annual")
V080 = {"bank": 559_215.0, "shadow_5": 568_009.0}


def run_days(days_px, p50s, battery: BatteryConfig, nameplate: float, costs, wear: float,
             budget: EfcBudget | None, soc0: float | None = None):
    """Locked cost-aware LP per day with the budget's LP cap; returns a per-day frame and the final SoC."""
    soc = battery.initial_soc if soc0 is None else soc0
    rows = []
    for day, px in days_px:
        extra = budget.extra_wear_eur_per_mwh() if budget is not None else 0.0
        caps = lp_caps(budget, battery.energy_mwh, nameplate)
        lp_costs = replace(costs, degradation_eur_per_mwh=float(wear) + extra)
        plan = solve_day_lp_with_costs(p50s[day], battery, BatteryState(soc=soc), lp_costs, **caps)
        act = settle_locked_schedule(plan, px, battery, soc)
        gin_h, gout_h = act["grid_in_mwh"].to_numpy(), act["grid_out_mwh"].to_numpy()
        gin, gout = float(gin_h.sum()), float(gout_h.sum())
        cash = float(np.sum(act["price"].to_numpy() * (gout_h - gin_h))
                     - (costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh) * (gin + gout))
        efc_now = warranty_units(gin, gout, battery.energy_mwh, basis="efc")
        npd = warranty_units(gin, gout, battery.energy_mwh, nameplate, basis="nameplate_discharge")
        binding = False
        if budget is not None:
            budget.record(efc_now if budget.basis == "efc" else npd)
            cap = next(iter(caps.values()))
            used = gin + gout if budget.basis == "efc" else gout
            binding = bool(used >= 0.999 * cap - 1e-9)
        rows.append({"day": day, "cash": cash, "efc_now": efc_now, "nameplate_discharge": npd, "binding": binding})
        soc = float(act["soc"].iloc[-1])
    return pd.DataFrame(rows).set_index("day"), soc


def mk_budget(policy: str, basis: str, reset: str = "none") -> EfcBudget:
    return EfcBudget(annual_efc=ANNUAL_EFC, daily_max_efc=DAILY_MAX_EFC, basis=basis, reset=reset, **POLICIES[policy])


def part_a(data, costs, base, fades, phys):
    days_px, p50s = data["W3"]
    out = {}
    for pol in POLICIES:
        for basis in BASES:
            cash, efc, npd = {}, {}, {}
            daily = None
            for s in SOH_GRID:
                bat = replace(base, energy_mwh=base.energy_mwh * s)
                df, _ = run_days(days_px, p50s, bat, base.energy_mwh, costs, phys, mk_budget(pol, basis))
                cash[s], efc[s], npd[s] = float(df.cash.sum()), float(df.efc_now.sum()), float(df.nameplate_discharge.sum())
                if s == 1.0:
                    daily = df
            life = {sh: lifecycle(SOH_GRID, [cash[s] for s in SOH_GRID], [efc[s] for s in SOH_GRID], f,
                                  horizon_years=HORIZON, discount_rate=WACC) for sh, f in fades.items()}
            r = {"policy": pol, "basis": basis,
                 "cash_by_soh": {str(k): v for k, v in cash.items()},
                 "efc_now_by_soh": {str(k): v for k, v in efc.items()},
                 "nameplate_discharge_by_soh": {str(k): v for k, v in npd.items()},
                 "npv_eur": life[0.5]["npv_eur"], "npv_share25": life[0.25]["npv_eur"], "npv_share75": life[0.75]["npv_eur"],
                 "soh_end": life[0.5]["soh_end"], "first_year_below_eol": life[0.5]["first_year_below_eol"],
                 "efc_total_15y": life[0.5]["efc_total"], "years": life[0.5]["years"], "_daily": daily}
            out[f"{pol}|{basis}"] = r
            print(f"A {pol:9s} {basis:20s} y1 cash {cash[1.0]:9.0f} EFC_now {efc[1.0]:6.1f} npd {npd[1.0]:6.1f} "
                  f"| SoH0.7 EFC_now {efc[0.7]:6.1f} | NPV {r['npv_eur']:9.0f} SoH15 {r['soh_end']*100:.1f}%", flush=True)
            gc.collect()
    return out


def part_b(data, costs, base, fade, phys):
    out = {}
    for pol in POLICIES:
        for reset in RESETS:
            for basis in BASES:
                budget = mk_budget(pol, basis, reset)
                soh, cum_efc, soc = 1.0, 0.0, None
                frames, years = [], []
                for y, w in enumerate(WINDOWS, start=1):
                    days_px, p50s = data[w]
                    bat = replace(base, energy_mwh=base.energy_mwh * soh)
                    if y > 1:
                        budget.start_warranty_year()  # anniversary on 1 Nov (no-op for reset="none")
                    df, soc = run_days(days_px, p50s, bat, base.energy_mwh, costs, phys, budget, soc0=soc)
                    frames.append(df)
                    cum_efc += float(df.efc_now.sum())
                    years.append({"year": y, "window": w, "soh_start": soh, "cash_eur": float(df.cash.sum()),
                                  "efc_now": float(df.efc_now.sum()), "nameplate_discharge": float(df.nameplate_discharge.sum()),
                                  "binding_days": int(df.binding.sum())})
                    soh = fade.soh(cum_efc, y)
                d = pd.concat(frames)
                pv = sum(yr["cash_eur"] / (1 + WACC) ** yr["year"] for yr in years)
                own = "efc_now" if basis == "efc" else "nameplate_discharge"
                key = f"{pol}|{reset}|{basis}"
                out[key] = {"policy": pol, "reset": reset, "basis": basis, "years": years,
                            "cash_3y_eur": float(d.cash.sum()), "pv_3y_eur": float(pv), "soh_after_3y": float(soh),
                            "efc_now_3y": float(d.efc_now.sum()), "nameplate_discharge_3y": float(d.nameplate_discharge.sum()),
                            "own_units_max_per_year": float(max(yr[own] for yr in years)),
                            "meets_own_warranty_every_year": bool(all(yr[own] <= ANNUAL_EFC + 0.5 for yr in years)),
                            "_daily": d.cash}
                r = out[key]
                print(f"B {key:34s} cash3y {r['cash_3y_eur']:9.0f} PV {r['pv_3y_eur']:9.0f} EFC_now {r['efc_now_3y']:7.1f} "
                      f"npd {r['nameplate_discharge_3y']:7.1f} SoH {soh*100:.2f}% own/yr {[round(yr[own], 1) for yr in years]}", flush=True)
                gc.collect()
    return out


def run(out_dir: Path | None = None) -> dict:
    t0 = time.time()
    costs = get_cost_preset("sourced")
    base = BatteryConfig()
    fades = {s: FadeModel.from_lifetime(cycle_share=s) for s in (0.25, 0.5, 0.75)}
    phys = round(physics_wear_addend(fades[0.5], cabinet_cost_eur_per_kwh()), 2)
    data = {w: _load(a, b) for w, (a, b) in WINDOWS.items()}
    print(f"loaded {sum(len(v[0]) for v in data.values())} days  {time.time()-t0:.0f}s", flush=True)
    A = part_a(data, costs, base, fades, phys)
    B = part_b(data, costs, base, fades[0.5], phys)

    def ci(a, b):
        return block_bootstrap_mean_diff_ci(a, b, block=7, n_boot=400, alpha=0.10, seed=0)

    ci_a = {pol: ci(A[f"{pol}|nameplate_discharge"]["_daily"].cash, A[f"{pol}|efc"]["_daily"].cash) for pol in POLICIES}
    ci_b = {}
    for pol in POLICIES:
        for basis in BASES:
            ci_b[f"{pol}|{basis}|annual_minus_none"] = ci(B[f"{pol}|annual|{basis}"]["_daily"], B[f"{pol}|none|{basis}"]["_daily"])
        for reset in RESETS:
            ci_b[f"{pol}|{reset}|nameplate_minus_efc"] = ci(B[f"{pol}|{reset}|nameplate_discharge"]["_daily"], B[f"{pol}|{reset}|efc"]["_daily"])
    res = {
        "paper_trading_only": True,
        "windows": WINDOWS,
        "policy": "locked cost-aware LP on causal 90-day hour-of-day climatology P50, settled at realised DA",
        "cash_definition": "market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear not deducted",
        "physics_wear_addend_eur_per_mwh_side": phys,
        "assumed": {"annual_budget_units": ANNUAL_EFC, "daily_max_units": DAILY_MAX_EFC, "bank_ref": 30.0, "shadow_lambda_max": 5.0,
                    "bases": {"efc": "(grid_in + grid_out) / (2 x current usable energy)",
                              "nameplate_discharge": "grid_out / nameplate energy (2 MWh)"},
                    "annual_reset": "at each 1 Nov anniversary (commissioning 2023-11-01); windows end 30 Oct, so 31 Oct is not traded",
                    "contract_forms": "stylised, not a specific vendor warranty",
                    "fade_model": "base (50 % cycle share), linear in current-capacity EFC and time, EoL 80 %",
                    "discount_rate_real": WACC, "horizon_years": HORIZON},
        "part_a_lifecycle": {k: {kk: vv for kk, vv in v.items() if kk != "_daily"} for k, v in A.items()},
        "part_a_reproduces_v080": {pol: abs(A[f"{pol}|efc"]["npv_eur"] - V080[pol]) < 1.0 for pol in POLICIES},
        "part_a_y1_daily_cash_nameplate_minus_efc": ci_a,
        "part_b_path": {k: {kk: vv for kk, vv in v.items() if kk != "_daily"} for k, v in B.items()},
        "part_b_daily_cash_ci": ci_b,
        "elapsed_s": time.time() - t0,
    }
    out = Path(out_dir or (ROOT / "results"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "warranty_variants.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    _figure(res, A, out / "warranty_variants.png")
    md = _render(res)
    (out / "WARRANTY_VARIANTS.md").write_text(md, encoding="utf-8")
    print(md)
    return res


def _figure(r, A, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 3, figsize=(15, 4.3))
    for key, ls in (("bank|efc", "-"), ("bank|nameplate_discharge", "--"), ("shadow_5|efc", "-"), ("shadow_5|nameplate_discharge", "--")):
        yrs = A[key]["years"]
        ax[0].plot([y["year"] for y in yrs], [100 * y["soh_start"] for y in yrs], ls=ls, label=key)
    ax[0].axhline(80, color="k", lw=0.8, ls=":")
    ax[0].set_xlabel("year"); ax[0].set_ylabel("SoH at start of year, %")
    ax[0].set_title("Part A: 15-y SoH path (price year repeated)", fontsize=9)
    ax[0].legend(fontsize=7)
    names = list(r["part_a_lifecycle"])
    ax[1].barh(names, [r["part_a_lifecycle"][n]["npv_eur"] / 1e3 for n in names], color=["tab:blue", "tab:orange"] * 2)
    ax[1].set_xlim(min(r["part_a_lifecycle"][n]["npv_eur"] for n in names) / 1e3 - 20, None); ax[1].invert_yaxis()
    ax[1].set_xlabel("15-y NPV, k€ (base fade)"); ax[1].set_title("Part A: NPV by warranty basis", fontsize=9)
    pb = r["part_b_path"]
    keys = list(pb)
    ax[2].barh(keys, [pb[k]["pv_3y_eur"] / 1e3 for k in keys], color=["tab:blue", "tab:orange"] * 4)
    ax[2].set_xlim(min(pb[k]["pv_3y_eur"] for k in keys) / 1e3 - 10, None); ax[2].invert_yaxis()
    ax[2].tick_params(axis="y", labelsize=7)
    ax[2].set_xlabel("PV of 3-y path cash, k€ (7 %)"); ax[2].set_title("Part B: 2023-11 → 2026-10 back to back", fontsize=9)
    fig.suptitle("Warranty contract variants (paper only; stylised ASSUMED contract forms)", fontsize=10)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def _fmt_ci(v):
    return f"{v['mean_diff']:+.2f} €/day [90 % CI {v['ci_low']:.2f}, {v['ci_high']:.2f}]"


def _render(r):
    rows_a = []
    for v in r["part_a_lifecycle"].values():
        rows_a.append(f"| {v['policy']} | {v['basis']} | {v['cash_by_soh']['1.0']:,.0f} | {v['efc_now_by_soh']['1.0']:.1f} | "
                      f"{v['nameplate_discharge_by_soh']['1.0']:.1f} | {v['efc_now_by_soh']['0.7']:.1f} | {v['soh_end']*100:.1f} | "
                      f"{v['efc_total_15y']:,.0f} | {v['npv_eur']:,.0f} | {v['npv_share25']:,.0f} | {v['npv_share75']:,.0f} |")
    rows_b = []
    for v in r["part_b_path"].values():
        e = " / ".join(f"{y['efc_now']:.0f}" for y in v["years"])
        n = " / ".join(f"{y['nameplate_discharge']:.0f}" for y in v["years"])
        rows_b.append(f"| {v['policy']} | {v['reset']} | {v['basis']} | {v['cash_3y_eur']:,.0f} | {v['pv_3y_eur']:,.0f} | {e} | {n} | "
                      f"{v['soh_after_3y']*100:.2f} | {'yes' if v['meets_own_warranty_every_year'] else 'no'} |")
    cia = "\n".join(f"- {p}: nameplate − efc, year-1 daily cash at SoH 1.0: {_fmt_ci(v)}"
                    for p, v in r["part_a_y1_daily_cash_nameplate_minus_efc"].items())
    cib = "\n".join(f"- {k}: {_fmt_ci(v)}" for k, v in r["part_b_daily_cash_ci"].items())
    A = r["assumed"]
    return f"""# Warranty contract variants: nameplate-throughput basis and annual reset (paper only)

Policy: {r['policy']}. Cash: {r['cash_definition']}. Battery 1 MW / 2 MWh nameplate, physics addend {r['physics_wear_addend_eur_per_mwh_side']:.2f} €/MWh per side.
ASSUMED: {A['annual_budget_units']:.0f} units/yr, ≤ {A['daily_max_units']:g} units/day, bank ref 30, shadow λ_max 5. Bases: `efc` = {A['bases']['efc']}; `nameplate_discharge` = {A['bases']['nameplate_discharge']}. Annual reset: {A['annual_reset']}. Contract forms are {A['contract_forms']}.

## Part A — 15-y lifecycle on 2025-11-01 → 2026-10-30 (SoH re-runs, price year repeated)

| Policy | Basis | Year-1 cash (€) | Year-1 EFC (current) | Year-1 discharge / nameplate | EFC (current) at SoH 0.7 | SoH after 15 y (%) | 15-y EFC | 15-y NPV base (€) | NPV share 25 % | NPV share 75 % |
|---|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(rows_a)}

`efc` rows reproduce v0.8.0: {r['part_a_reproduces_v080']}.

{cia}

## Part B — continuous path 2023-11-01 → 2026-10-30 (SoC carried, SoH updated each anniversary)

| Policy | Reset | Basis | 3-y cash (€) | PV at 7 % (€) | EFC (current) per year | discharge / nameplate per year | SoH after 3 y (%) | Meets own warranty every year |
|---|---|---|---|---|---|---|---|---|
{chr(10).join(rows_b)}

Daily-cash differences over the 1,093 days (7-day block bootstrap, 400 draws):
{cib}

![warranty variants](warranty_variants.png)

Paper trading only. These are backtests on historical day-ahead prices with a climatology forecast, not trading performance.
"""


def main(argv=None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

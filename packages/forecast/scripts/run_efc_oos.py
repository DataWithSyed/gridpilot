#!/usr/bin/env python3
"""Out-of-sample (walk-forward) test of the warranty-budget policies (paper only).

v0.8.0 reported the shadow-price EFC budget (lambda_max <= 5: 568,009 € 15-y NPV) and a
hindsight constant addend (8.77 €/MWh) chosen on the SAME year they were scored on
(2025-11-01 → 2026-10-30). Here every choice is made on earlier years first:

* windows W1 2023-11-01 → 2024-10-30, W2 2024-11-01 → 2025-10-30, W3 2025-11-01 → 2026-10-30
  (Europe/Berlin; W3 is the published window);
* candidates: addend-10 proxy, physics addend 1.63 with flat / banked budget, banked + shadow
  addend with lambda_max in {2.5, 5, 10, 20}, physics uncapped (reference, breaks the warranty),
  and a constant addend bisected to 365 EFC on the calibration window(s);
* rolling splits W1 → W2 and W2 → W3, plus expanding W1+W2 → W3; selection rule in
  ``gridpilot_forecast.policy_selection.select_policy``.

Everything else is unchanged from ``run_efc_cap.py``: causal 90-day hour-of-day climatology P50,
locked cost-aware LP settled at realised DA, sourced fees (ECC 0.015 €/MWh), SoH re-runs at
1.0/0.9/0.8/0.7, 15-y lifecycle at 7 % real (base cycle share 50 %). ASSUMED warranty
365 EFC/yr, ≤ 2 EFC/day.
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

ROOT = Path(__file__).resolve().parents[1]
PKG = Path(__file__).resolve().parents[3]
for extra in (PKG / "packages" / "forecast" / "src", PKG / "packages" / "core" / "src",
              PKG / "packages" / "backtest" / "src", PKG / "packages" / "risk" / "src", ROOT / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from gridpilot_backtest.costs import get_cost_preset  # noqa: E402
from gridpilot_backtest.metrics import block_bootstrap_mean_diff_ci  # noqa: E402
from gridpilot_core.battery import BatteryConfig  # noqa: E402
from gridpilot_forecast.degradation import FadeModel, cabinet_cost_eur_per_kwh, lifecycle, physics_wear_addend  # noqa: E402
from gridpilot_forecast.policy_selection import (  # noqa: E402
    Candidate,
    bisect_addend,
    regret,
    select_policy,
    walk_forward_splits,
)
from run_degradation_sweep import HORIZON, SOH_GRID, WACC, year_run  # noqa: E402
from run_efc_cap import ANNUAL_EFC, DAILY_MAX_EFC, _load, year_run_capped  # noqa: E402

WINDOWS = {"W1": ("2023-11-01", "2024-10-30"), "W2": ("2024-11-01", "2025-10-30"), "W3": ("2025-11-01", "2026-10-30")}
LAMBDAS = (2.5, 5.0, 10.0, 20.0)
TUNED = "const_addend_tuned"


def evaluate(days_px, p50s, cand: Candidate, costs, base: BatteryConfig, fades: dict) -> dict:
    cash, efc, daily = {}, {}, None
    for s in SOH_GRID:
        bat = replace(base, energy_mwh=base.energy_mwh * s)
        ser, _, e = year_run_capped(days_px, p50s, bat, costs, cand.wear, cand.budget(ANNUAL_EFC, DAILY_MAX_EFC))
        cash[s], efc[s] = float(ser.sum()), float(e.sum())
        if s == 1.0:
            daily = ser
    life = {sh: lifecycle(SOH_GRID, [cash[s] for s in SOH_GRID], [efc[s] for s in SOH_GRID], f,
                          horizon_years=HORIZON, discount_rate=WACC) for sh, f in fades.items()}
    return {"wear": cand.wear, "mode": cand.mode, "lambda_max": cand.lambda_max,
            "cash_y1": cash[1.0], "efc_y1": efc[1.0], "npv_eur": life[0.5]["npv_eur"],
            "npv_share25": life[0.25]["npv_eur"], "npv_share75": life[0.75]["npv_eur"],
            "soh_end": life[0.5]["soh_end"],
            "warranty_every_year": bool(all(y["efc"] <= ANNUAL_EFC + 0.5 for y in life[0.5]["years"])),
            "_daily": daily}


def run(out_dir: Path | None = None) -> dict:
    t0 = time.time()
    costs = get_cost_preset("sourced")
    base = BatteryConfig()
    fades = {s: FadeModel.from_lifetime(cycle_share=s) for s in (0.25, 0.5, 0.75)}
    phys = round(physics_wear_addend(fades[0.5], cabinet_cost_eur_per_kwh()), 2)
    static = [Candidate("proxy_addend10", 10.0), Candidate("physics_uncapped", phys),
              Candidate("physics_flat_cap", phys, "flat"), Candidate("physics_bank_cap", phys, "bank")]
    static += [Candidate(f"physics_shadow_{lam:g}", phys, "shadow", lam) for lam in LAMBDAS]
    static_modes = {c.name: c.mode for c in static}

    data, scores, tuned = {}, {}, {}
    for w, (a, b) in WINDOWS.items():
        days_px, p50s = _load(a, b)
        data[w] = (days_px, p50s)
        scores[w] = {c.name: evaluate(days_px, p50s, c, costs, base, fades) for c in static}
        tuned[w] = bisect_addend(lambda x: year_run(days_px, p50s, base, costs, x)[1] / (2 * base.energy_mwh),
                                 ANNUAL_EFC, lo=0.0, hi=30.0, iters=10)
        scores[w][f"{TUNED}_insample"] = evaluate(days_px, p50s, Candidate(TUNED, tuned[w]), costs, base, fades)
        print(f"{w} {a}→{b}: {len(days_px)} d, tuned addend {tuned[w]:.3f}  {time.time()-t0:.0f}s", flush=True)
        for n, s in scores[w].items():
            print(f"   {n:26s} cash {s['cash_y1']:9.0f}  EFC {s['efc_y1']:6.1f}  NPV {s['npv_eur']:9.0f}", flush=True)
        gc.collect()

    splits = walk_forward_splits(list(WINDOWS), expanding=False) + [(["W1", "W2"], "W3")]
    results = []
    for calib, test in splits:
        addend = float(np.mean([tuned[c] for c in calib]))
        # calibration scores: static candidates + the tuned addend's in-sample score
        cal = {n: [scores[c][n] for c in calib] for n in scores[calib[0]] if not n.startswith(TUNED)}
        cal[TUNED] = [scores[c][f"{TUNED}_insample"] for c in calib]
        days_px, p50s = data[test]
        test_scores = {n: s for n, s in scores[test].items() if not n.startswith(TUNED)}
        test_scores[TUNED] = evaluate(days_px, p50s, Candidate(TUNED, addend), costs, base, fades)
        brief = {k: {"npv_eur": v["npv_eur"], "efc_y1": v["efc_y1"]} for k, v in test_scores.items()}
        sel = {}
        # pool "all": every candidate incl. the addend tuned on the calibration window(s)
        # pool "budget_only": only policies whose warranty compliance is structural (flat/bank/shadow)
        for pool in ("all", "budget_only"):
            cand = {k: vs for k, vs in cal.items()
                    if pool == "all" or (k in static_modes and static_modes[k] is not None)}
            chosen = select_policy({k: [{"npv_eur": v["npv_eur"], "efc_y1": v["efc_y1"]} for v in vs]
                                    for k, vs in cand.items()}, ANNUAL_EFC)
            rg = regret(brief, chosen, annual_efc=ANNUAL_EFC)
            rg["chosen_meets_warranty_on_test"] = bool(test_scores[chosen]["efc_y1"] <= ANNUAL_EFC + 0.5)
            ci = {ref: block_bootstrap_mean_diff_ci(test_scores[chosen]["_daily"], test_scores[ref]["_daily"],
                                                    block=7, n_boot=400, alpha=0.10, seed=0)
                  for ref in ("proxy_addend10", "physics_bank_cap") if ref != chosen}
            sel[pool] = {"chosen": chosen, "regret": rg, "daily_cash_ci_chosen_minus": ci}
        row = {"calibration": calib, "test": test, "selection": sel, "tuned_addend_from_calibration": addend,
               "tuned_addend_insample_on_test": tuned[test],
               "test_table": {k: {kk: vv for kk, vv in v.items() if kk != "_daily"} for k, v in test_scores.items()}}
        ts = test_scores
        for pool, v in sel.items():
            c = v["chosen"]
            print(f"{'+'.join(calib)} → {test} [{pool}]: chosen {c}  test NPV {ts[c]['npv_eur']:.0f} EFC {ts[c]['efc_y1']:.1f} "
                  f"(bank {ts['physics_bank_cap']['npv_eur']:.0f}, proxy {ts['proxy_addend10']['npv_eur']:.0f}); "
                  f"regret {_fmt_regret(v['regret'])}", flush=True)
        results.append(row)

    res = {
        "paper_trading_only": True,
        "windows": WINDOWS,
        "policy": "locked cost-aware LP on causal 90-day hour-of-day climatology P50, settled at realised DA",
        "cash_definition": "market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear not deducted",
        "physics_wear_addend_eur_per_mwh_side": phys,
        "assumed": {"annual_efc_budget": ANNUAL_EFC, "daily_max_efc": DAILY_MAX_EFC, "bank_ref_efc": 30.0,
                    "lambda_grid": list(LAMBDAS), "selection": "max mean 15-y NPV (base fade) s.t. calibration year-1 EFC <= 365.5; pools 'all' and 'budget_only' (flat/bank/shadow)",
                    "expanding_tuned_addend": "mean of the per-window bisected addends",
                    "discount_rate_real": WACC, "horizon_years": HORIZON, "price_year_repeated": True},
        "tuned_addend_by_window": tuned,
        "per_window": {w: {n: {k: v for k, v in s.items() if k != "_daily"} for n, s in sc.items()} for w, sc in scores.items()},
        "walk_forward": results,
        "w3_matches_v080_bank_npv": abs(scores["W3"]["physics_bank_cap"]["npv_eur"] - 559_215) < 1.0,
        "elapsed_s": time.time() - t0,
    }
    out = Path(out_dir or (ROOT / "results"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "efc_oos.json").write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    _figure(res, out / "efc_oos.png")
    md = _render(res)
    (out / "EFC_OOS.md").write_text(md, encoding="utf-8")
    print(md)
    return res


def _fmt_regret(rg: dict) -> str:
    return "n/a (breaks warranty)" if rg["regret_eur"] is None else f"{rg['regret_eur']:,.0f}"


def _figure(r: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = ["proxy_addend10", "physics_flat_cap", "physics_bank_cap"] + [f"physics_shadow_{lam:g}" for lam in LAMBDAS] + [TUNED]
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.4))
    width = 0.27
    for i, wf in enumerate(r["walk_forward"]):
        tt = wf["test_table"]
        lab = f"{'+'.join(wf['calibration'])}→{wf['test']}"
        ax[0].barh(np.arange(len(names)) + i * width, [tt[n]["npv_eur"] / 1e3 for n in names], height=width, label=lab)
        ax[1].barh(np.arange(len(names)) + i * width, [tt[n]["efc_y1"] for n in names], height=width, label=lab)
    for a in ax:
        a.set_yticks(np.arange(len(names)) + width, names, fontsize=8)
        a.invert_yaxis()
        a.legend(fontsize=8)
    lo = min(wf["test_table"][n]["npv_eur"] for wf in r["walk_forward"] for n in names) / 1e3
    ax[0].set_xlim(lo - 30, None)
    ax[0].set_xlabel("15-y NPV on the TEST window, k€ (base fade)")
    ax[1].axvline(ANNUAL_EFC, color="k", ls="--", lw=0.8)
    ax[1].set_xlabel("year-1 EFC on the TEST window (warranty 365)")
    lo_e = min(wf["test_table"][n]["efc_y1"] for wf in r["walk_forward"] for n in names)
    ax[1].set_xlim(lo_e - 20, None)
    fig.suptitle("Warranty-budget policies out of sample (paper only); tuned addend uses the calibration value", fontsize=10)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def _render(r: dict) -> str:
    lines = [f"# Out-of-sample test of the warranty-budget policies (paper only)", "",
             f"Policy: {r['policy']}. Cash: {r['cash_definition']}. Battery 1 MW / 2 MWh, physics addend "
             f"{r['physics_wear_addend_eur_per_mwh_side']:.2f} €/MWh per side. ASSUMED warranty "
             f"{r['assumed']['annual_efc_budget']:.0f} EFC/yr, ≤ {r['assumed']['daily_max_efc']:g} EFC/day. "
             f"Selection: {r['assumed']['selection']}.", "",
             "## Per window (each scored in-sample)", "",
             "| Policy | " + " | ".join(f"{w} cash y1 (€) | {w} EFC | {w} NPV (€)" for w in r["windows"]) + " |",
             "|---|" + "---|---|---|" * len(r["windows"])]
    for n in r["per_window"]["W1"]:
        lines.append(f"| `{n}` | " + " | ".join(
            f"{r['per_window'][w][n]['cash_y1']:,.0f} | {r['per_window'][w][n]['efc_y1']:.0f} | {r['per_window'][w][n]['npv_eur']:,.0f}"
            for w in r["windows"]) + " |")
    lines += ["", "Tuned constant addend (bisected to 365 EFC in each window): " +
              ", ".join(f"{w} {v:.2f}" for w, v in r["tuned_addend_by_window"].items()) + " €/MWh.",
              f"W3 bank row reproduces the v0.8.0 published 559,215 €: **{r['w3_matches_v080_bank_npv']}**.", "",
              "## Walk-forward", "",
              "Pool `all` includes the constant addend bisected to 365 EFC on the calibration window(s); pool `budget_only` "
              "allows only policies whose warranty compliance is structural (flat / bank / shadow budgets).", "",
              "| Calibration → test | Pool | Chosen | Chosen NPV on test (€) | Chosen EFC on test | Meets warranty on test | Bank NPV (€) | Proxy NPV (€) (EFC) | Best feasible on test | Regret vs best feasible (€) |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for wf in r["walk_forward"]:
        tt = wf["test_table"]
        for pool, v in wf["selection"].items():
            c, rg = v["chosen"], v["regret"]
            lines.append(f"| {'+'.join(wf['calibration'])} → {wf['test']} | {pool} | `{c}` | {tt[c]['npv_eur']:,.0f} | {tt[c]['efc_y1']:.0f} | "
                         f"{'yes' if rg['chosen_meets_warranty_on_test'] else '**no**'} | {tt['physics_bank_cap']['npv_eur']:,.0f} | "
                         f"{tt['proxy_addend10']['npv_eur']:,.0f} ({tt['proxy_addend10']['efc_y1']:.0f}) | `{rg['best_in_hindsight']}` | {_fmt_regret(rg)} |")
    lines += ["", "Carried tuned addend: " + "; ".join(
        f"{'+'.join(wf['calibration'])} → {wf['test']}: {wf['tuned_addend_from_calibration']:.2f} €/MWh "
        f"(test-window in-sample value {wf['tuned_addend_insample_on_test']:.2f})" for wf in r["walk_forward"]) + ".", "",
        "Daily cash on the test window (7-day block bootstrap, 400 draws, 90 % CI):"]
    for wf in r["walk_forward"]:
        for pool, v in wf["selection"].items():
            for ref, c in v["daily_cash_ci_chosen_minus"].items():
                lines.append(f"- {'+'.join(wf['calibration'])} → {wf['test']} [{pool}]: `{v['chosen']}` − `{ref}`: "
                             f"{c['mean_diff']:+.2f} €/day [{c['ci_low']:.2f}, {c['ci_high']:.2f}]")
    lines += ["", "![EFC OOS](efc_oos.png)", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.parse_args(argv)
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

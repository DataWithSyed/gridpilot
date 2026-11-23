"""Re-value the published degradation and warranty lifecycles with asset terms (v0.11.0). Paper only.

Inputs are the stored one-year paper results re-run at SoH 1.0 / 0.9 / 0.8 / 0.7
(``results/degradation_sweep.json`` grid, ``results/warranty_variants.json`` Part A). No LP is
re-solved, so this runs in seconds and uses no market data beyond what those files already hold.
For every policy the NPV is recomputed under terminal = none | marginal | remaining_life and
augmentation off | on (cost factor 1.0, sensitivity 0.7), and the decisions of v0.7.0
(best wear addend) and v0.10.0 (nameplate-discharge vs EFC basis) are re-checked.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = Path(__file__).resolve().parents[3]
for extra in (PKG / "packages" / "forecast" / "src", PKG / "packages" / "core" / "src",
              PKG / "packages" / "backtest" / "src", PKG / "packages" / "risk" / "src"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from gridpilot_forecast.asset_value import lifecycle_asset  # noqa: E402
from gridpilot_forecast.degradation import FadeModel, cabinet_cost_eur_per_kwh  # noqa: E402

RES = ROOT / "results"
SCENARIOS = [  # (name, terminal, augment, aug_cost_factor)
    ("market_only", "none", False, 1.0),
    ("marginal", "marginal", False, 1.0),
    ("remaining_life", "remaining_life", False, 1.0),
    ("augment", "none", True, 1.0),
    ("augment+marginal", "marginal", True, 1.0),
    ("augment0.7+marginal", "marginal", True, 0.7),
]


def run(out_dir: Path | None = None) -> dict:
    out = Path(out_dir) if out_dir else RES
    ds = json.loads((RES / "degradation_sweep.json").read_text())
    wv = json.loads((RES / "warranty_variants.json").read_text())
    E = float(ds["battery"]["energy_mwh"])
    capex = cabinet_cost_eur_per_kwh() * 1000.0
    rate, H = float(ds["assumed"]["discount_rate_real"]), int(ds["assumed"]["horizon_years"])
    soh_grid = [float(s) for s in ds["assumed"]["soh_grid"]]
    fades = {float(k): FadeModel(**v) for k, v in ds["fade_models"].items()}

    def fmt(x):
        return f"{x:g}"

    sweep = {}
    for share, fade in fades.items():
        for w in ds["wears"]:
            cash = [ds["grid"][f"{fmt(w)}|{fmt(s)}"]["cash_eur"] for s in soh_grid]
            efc = [ds["grid"][f"{fmt(w)}|{fmt(s)}"]["efc"] for s in soh_grid]
            for name, term, aug, f in SCENARIOS:
                r = lifecycle_asset(soh_grid, cash, efc, fade, energy_mwh=E, capex_eur_per_mwh=capex,
                                    horizon_years=H, discount_rate=rate, terminal=term, augment=aug, aug_cost_factor=f)
                r.pop("years")
                sweep[f"{share}|{w}|{name}"] = r
    # reproduction of the published market-only NPVs
    rep = max(abs(sweep[f"{s}|{w}|market_only"]["npv_total_eur"] - ds["lifecycle"][f"{fmt(s)}|{fmt(w)}"]["npv_eur"])
              for s in fades for w in ds["wears"])
    best = {}
    for share in fades:
        for name, *_ in SCENARIOS:
            vals = {w: sweep[f"{share}|{w}|{name}"]["npv_total_eur"] for w in ds["wears"]}
            wb = max(vals, key=vals.get)
            best[f"{share}|{name}"] = {"best_wear": wb, "npv_eur": vals[wb],
                                       "npv_wear_1.63": vals[1.63], "npv_wear_5": vals[5.0],
                                       "best_minus_5": vals[wb] - vals[5.0], "wear0_minus_5": vals[0.0] - vals[5.0]}

    fade_w = fades[0.5]
    warranty = {}
    for key, v in wv["part_a_lifecycle"].items():
        cash = [v["cash_by_soh"][str(s)] for s in soh_grid]
        efc = [v["efc_now_by_soh"][str(s)] for s in soh_grid]
        for name, term, aug, f in SCENARIOS:
            r = lifecycle_asset(soh_grid, cash, efc, fade_w, energy_mwh=E, capex_eur_per_mwh=capex,
                                horizon_years=H, discount_rate=rate, terminal=term, augment=aug, aug_cost_factor=f)
            r.pop("years")
            warranty[f"{key}|{name}"] = r
    rep_w = max(abs(warranty[f"{k}|market_only"]["npv_total_eur"] - v["npv_eur"]) for k, v in wv["part_a_lifecycle"].items())
    basis_gain = {}
    for pol in ("bank", "shadow_5"):
        for name, *_ in SCENARIOS:
            a = warranty[f"{pol}|nameplate_discharge|{name}"]["npv_total_eur"]
            b = warranty[f"{pol}|efc|{name}"]["npv_total_eur"]
            basis_gain[f"{pol}|{name}"] = {"nameplate_minus_efc_eur": a - b}
    res = {"paper_trading_only": True,
           "inputs": ["results/degradation_sweep.json (grid, fade_models, lifecycle)",
                      "results/warranty_variants.json (part_a_lifecycle)"],
           "cabinet_eur_per_mwh_2026": capex, "energy_mwh": E, "discount_rate_real": rate, "horizon_years": H,
           "assumed": {"terminal_marginal": "(SoH_H - EoL) * E * cabinet cost, credit or charge",
                       "terminal_remaining_life": "(SoH_H - EoL)/(1 - EoL) * E * cabinet cost (upper sensitivity)",
                       "augmentation": "restore SoH to EoL at end of any year below EoL (not in the final year), "
                                       "cost factor x cabinet cost, flat real; added cells fade like the fleet",
                       "aug_cost_factor_sensitivity": 0.7},
           "reproduces_published_npv_max_abs_diff_eur": {"degradation_sweep": rep, "warranty_part_a": rep_w},
           "sweep": sweep, "sweep_best_wear": best, "warranty": warranty, "warranty_basis_gain": basis_gain}
    out.mkdir(parents=True, exist_ok=True)
    (out / "asset_value.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    (out / "ASSET_VALUE.md").write_text(_render(res, ds["wears"]), encoding="utf-8")
    _figure(res, ds["wears"], out / "asset_value.png")
    return res


def _render(r: dict, wears) -> str:
    names = [s[0] for s in SCENARIOS]
    L = ["# Lifecycle NPV with terminal capacity value and augmentation (v0.11.0)", "",
         "Paper trading only. Generated by `packages/forecast/scripts/run_asset_value.py` from the stored one-year SoH",
         "re-runs of v0.7.0 (`degradation_sweep.json`) and v0.10.0 (`warranty_variants.json`, Part A). No LP re-solved.",
         f"Cabinet {r['cabinet_eur_per_mwh_2026']:,.0f} €/MWh (NREL/TP-6A40-93281 via ECB 2024 FX), E = {r['energy_mwh']} MWh, "
         f"{r['discount_rate_real']*100:.0f} % real, {r['horizon_years']} y. Market-only NPVs reproduce the published ones "
         f"(max |diff| {max(r['reproduces_published_npv_max_abs_diff_eur'].values()):.2e} €).", "",
         "Scenarios: `market_only` = v0.7.0; `marginal` = ± (SoH₁₅ − 0.8)·E·capex at year 15; `remaining_life` = "
         "(SoH₁₅ − 0.8)/0.2·E·capex; `augment` = restore SoH to 0.8 when it falls below (cost × 1.0 or 0.7 capex).", "",
         "## Wear-addend sweep (cycle share 50 %), 15-y NPV €", "",
         "| addend €/MWh | SoH₁₅ market | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    for w in wears:
        row = [f"{w:g}", f"{r['sweep'][f'0.5|{w}|market_only']['soh_end']*100:.1f} %"]
        row += [f"{r['sweep'][f'0.5|{w}|{n}']['npv_total_eur']:,.0f}" for n in names]
        L.append("| " + " | ".join(row) + " |")
    L += ["", "Best addend per scenario and cycle share (NPV-maximising; published preset is 5):", "",
          "| cycle share | scenario | best addend | NPV € | best − addend 5 € | addend 0 − addend 5 € |", "|---|---|---|---|---|---|"]
    for k, v in r["sweep_best_wear"].items():
        sh, n = k.split("|")
        L.append(f"| {sh} | {n} | {v['best_wear']:g} | {v['npv_eur']:,.0f} | {v['best_minus_5']:+,.0f} | {v['wear0_minus_5']:+,.0f} |")
    L += ["", "## Warranty Part A (W3, physics addend 1.63, 365 EFC/yr)", "",
          "| policy | basis | SoH₁₅ (no aug.) | " + " | ".join(names) + " |", "|---|---|---|" + "---|" * len(names)]
    for pol in ("bank", "shadow_5"):
        for basis in ("efc", "nameplate_discharge"):
            k = f"{pol}|{basis}"
            row = [pol, basis, f"{r['warranty'][f'{k}|market_only']['soh_end']*100:.1f} %"]
            row += [f"{r['warranty'][f'{k}|{n}']['npv_total_eur']:,.0f}" for n in names]
            L.append("| " + " | ".join(row) + " |")
    L += ["", "Nameplate-discharge basis minus EFC basis, NPV €:", "", "| policy | " + " | ".join(names) + " |",
          "|---|" + "---|" * len(names)]
    for pol in ("bank", "shadow_5"):
        L.append(f"| {pol} | " + " | ".join(f"{r['warranty_basis_gain'][f'{pol}|{n}']['nameplate_minus_efc_eur']:+,.0f}"
                                             for n in names) + " |")
    L += ["", "All asset terms are ASSUMED valuation conventions (see module docstring); deterministic, no CI. "
          "Paper trading only; no real-money claim.", ""]
    return "\n".join(L)


def _figure(r: dict, wears, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.4))
    for n, st in (("market_only", "o-"), ("marginal", "s-"), ("remaining_life", "^-"), ("augment+marginal", "d--")):
        ax[0].plot(wears, [r["sweep"][f"0.5|{w}|{n}"]["npv_total_eur"] / 1e3 for w in wears], st, label=n, ms=4)
    ax[0].axvline(5, color="grey", lw=0.7, ls=":")
    ax[0].set_xlabel("wear addend €/MWh per side"); ax[0].set_ylabel("15-y NPV, k€ (paper)")
    ax[0].set_title("Degradation sweep: does the asset term move the optimum?", fontsize=9); ax[0].legend(fontsize=7.5)
    names = [s[0] for s in SCENARIOS]
    for i, pol in enumerate(("bank", "shadow_5")):
        ax[1].bar([j + 0.38 * i for j in range(len(names))],
                  [r["warranty_basis_gain"][f"{pol}|{n}"]["nameplate_minus_efc_eur"] / 1e3 for n in names], 0.38, label=pol)
    ax[1].set_xticks([j + 0.19 for j in range(len(names))], names, rotation=25, ha="right", fontsize=7.5)
    ax[1].axhline(0, color="k", lw=0.7)
    ax[1].set_ylabel("nameplate − EFC basis, k€ NPV"); ax[1].legend(fontsize=7.5)
    ax[1].set_title("Warranty basis gain after crediting the asset", fontsize=9)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    r = run(a.out)
    print(json.dumps({"reproduction": r["reproduces_published_npv_max_abs_diff_eur"],
                      "best": r["sweep_best_wear"], "basis_gain": r["warranty_basis_gain"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

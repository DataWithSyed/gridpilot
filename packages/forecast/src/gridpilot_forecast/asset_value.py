"""Lifecycle NPV with end-of-horizon capacity credit and in-life augmentation (v0.11.0).

Paper trading only. :func:`gridpilot_forecast.degradation.lifecycle` (v0.7.0) values market cash
only: a policy that cycles harder and ends the 15 years with less state of health (SoH) is
not charged for the capacity it used up, and one that ends *below* end of life (EoL) is not
charged for restoring it. v0.10.0 flagged that this overstates the nameplate-basis gain.
This module adds the missing asset terms on top of the same year-by-year SoH path.

Terminal-value conventions (all ASSUMED, labelled; cabinet cost from NREL/TP-6A40-93281 via
:func:`degradation.cabinet_cost_eur_per_kwh`, 178.5 €/kWh in 2026, flat in real terms):

* ``"none"``: v0.7.0 behaviour (no terminal term), reproduces every published NPV.
* ``"marginal"``: capacity above EoL at year H is credited, capacity below EoL is charged, at
  the cabinet cost per MWh: ``(SoH_H − EoL) · E · capex``. This is the same price the physics
  wear addend already uses for one MWh of faded capacity, so it is the internally consistent choice.
* ``"remaining_life"``: straight-line remaining life of the whole cabinet,
  ``(SoH_H − EoL)/(1 − EoL) · E · capex`` (5× the marginal value per SoH point at EoL 0.8). An upper
  sensitivity: it treats every point of SoH as a share of a full replacement.

Augmentation (``augment=True``, ASSUMED): at the end of any year in which SoH falls below EoL,
capacity ``(EoL − SoH) · E`` is added at ``aug_cost_factor`` × cabinet cost (paid that year), and
SoH is reset to EoL. Added cells are assumed to fade like the fleet afterwards (no fresh-cell bonus).
EoL itself is the warranty/contract floor, so the next year is traded at SoH = EoL.
"""
from __future__ import annotations

import numpy as np

from .degradation import FadeModel, interp_by_soh

TERMINAL_MODES = ("none", "marginal", "remaining_life")


def terminal_value_eur(soh_end: float, fade: FadeModel, energy_mwh: float, capex_eur_per_mwh: float,
                       mode: str = "marginal") -> float:
    """Undiscounted terminal capacity value at the end of the horizon (negative below EoL)."""
    if mode not in TERMINAL_MODES:
        raise ValueError(f"mode must be one of {TERMINAL_MODES}")
    if mode == "none":
        return 0.0
    margin = float(soh_end) - fade.eol_soh
    if mode == "marginal":
        return margin * energy_mwh * capex_eur_per_mwh
    return margin / (1.0 - fade.eol_soh) * energy_mwh * capex_eur_per_mwh


def lifecycle_asset(soh_grid, cash_by_soh, efc_by_soh, fade: FadeModel, *, energy_mwh: float,
                    capex_eur_per_mwh: float, horizon_years: int = 15, discount_rate: float = 0.07,
                    terminal: str = "none", augment: bool = False, aug_cost_factor: float = 1.0) -> dict:
    """Same SoH path and cash interpolation as :func:`degradation.lifecycle`, plus asset terms.

    Calendar fade is applied on calendar years since commissioning and cycle fade on cumulative
    EFC, exactly as in ``FadeModel.soh``; augmentation is tracked as an additive SoH top-up.
    """
    g = np.append(np.asarray(soh_grid, float), 0.0)
    c = np.append(np.asarray(cash_by_soh, float), 0.0)
    e = np.append(np.asarray(efc_by_soh, float), 0.0)
    soh, efc_cum, topup = 1.0, 0.0, 0.0
    npv_market, npv_aug, aug_mwh = 0.0, 0.0, 0.0
    years, eol_year, aug_years = [], None, []
    for y in range(1, horizon_years + 1):
        cash_y = interp_by_soh(g, c, soh)
        efc_y = interp_by_soh(g, e, soh)
        df = (1 + discount_rate) ** y
        npv_market += cash_y / df
        efc_cum += efc_y
        soh = fade.soh(efc_cum, y) + topup
        row = {"year": y, "cash_eur": cash_y, "efc": efc_y, "soh_end_of_year": soh, "augment_mwh": 0.0}
        if eol_year is None and soh < fade.eol_soh - 1e-12:
            eol_year = y
        if augment and soh < fade.eol_soh - 1e-12 and y < horizon_years:
            add = fade.eol_soh - soh
            cost = add * energy_mwh * capex_eur_per_mwh * aug_cost_factor
            npv_aug -= cost / df
            aug_mwh += add * energy_mwh
            topup += add
            soh = fade.eol_soh
            row["augment_mwh"] = add * energy_mwh
            row["soh_before_augment"] = row["soh_end_of_year"]
            row["soh_end_of_year"] = soh
            aug_years.append(y)
        years.append(row)
    tv = terminal_value_eur(soh, fade, energy_mwh, capex_eur_per_mwh, terminal)
    npv_tv = tv / (1 + discount_rate) ** horizon_years
    return {"npv_market_eur": float(npv_market), "npv_augmentation_eur": float(npv_aug),
            "npv_terminal_eur": float(npv_tv), "npv_total_eur": float(npv_market + npv_aug + npv_tv),
            "soh_end": float(soh), "efc_total": float(efc_cum), "first_year_below_eol": eol_year,
            "augmented_mwh": float(aug_mwh), "augment_years": aug_years, "terminal_mode": terminal,
            "augment": bool(augment), "years": years}

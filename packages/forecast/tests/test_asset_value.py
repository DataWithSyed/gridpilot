"""Lifecycle NPV with terminal capacity value and augmentation (v0.11.0)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in ("packages/forecast/src", "packages/core/src", "packages/backtest/src", "packages/risk/src"):
    sys.path.insert(0, str(ROOT / p))

from gridpilot_forecast.asset_value import lifecycle_asset, terminal_value_eur  # noqa: E402
from gridpilot_forecast.degradation import FadeModel, lifecycle  # noqa: E402

GRID = [1.0, 0.9, 0.8, 0.7]


def _inputs(efc1=600.0):
    cash = [70000.0, 63000.0, 56000.0, 49000.0]
    efc = [efc1, efc1 * 1.01, efc1 * 1.02, efc1 * 1.03]
    return cash, efc


def test_market_only_reproduces_v070_lifecycle():
    fade = FadeModel.from_lifetime()
    for efc1 in (200.0, 365.0, 640.0):
        cash, efc = _inputs(efc1)
        a = lifecycle(GRID, cash, efc, fade)
        b = lifecycle_asset(GRID, cash, efc, fade, energy_mwh=2.0, capex_eur_per_mwh=178_492.0)
        assert b["npv_total_eur"] == pytest.approx(a["npv_eur"], rel=1e-12)
        assert b["soh_end"] == pytest.approx(a["soh_end"]) and b["first_year_below_eol"] == a["first_year_below_eol"]


def test_terminal_value_signs_and_ratio():
    fade = FadeModel.from_lifetime()
    up = terminal_value_eur(0.83, fade, 2.0, 100_000.0, "marginal")
    dn = terminal_value_eur(0.78, fade, 2.0, 100_000.0, "marginal")
    assert up == pytest.approx(0.03 * 2 * 100_000) and dn == pytest.approx(-0.02 * 2 * 100_000)
    rl = terminal_value_eur(0.83, fade, 2.0, 100_000.0, "remaining_life")
    assert rl == pytest.approx(up / 0.2)
    assert terminal_value_eur(0.5, fade, 2.0, 1.0, "none") == 0.0
    with pytest.raises(ValueError):
        terminal_value_eur(0.9, fade, 2.0, 1.0, "bogus")


def test_augmentation_floors_soh_and_costs_money():
    fade = FadeModel.from_lifetime()
    cash, efc = _inputs(700.0)  # cycles hard enough to cross EoL before year 15
    base = lifecycle_asset(GRID, cash, efc, fade, energy_mwh=2.0, capex_eur_per_mwh=178_492.0)
    assert base["first_year_below_eol"] is not None and base["first_year_below_eol"] < 15
    aug = lifecycle_asset(GRID, cash, efc, fade, energy_mwh=2.0, capex_eur_per_mwh=178_492.0, augment=True)
    for row in aug["years"][:-1]:
        assert row["soh_end_of_year"] >= fade.eol_soh - 1e-12
    assert aug["augmented_mwh"] > 0 and aug["npv_augmentation_eur"] < 0
    assert aug["npv_market_eur"] > base["npv_market_eur"]  # more capacity -> more cash
    free = lifecycle_asset(GRID, cash, efc, fade, energy_mwh=2.0, capex_eur_per_mwh=178_492.0, augment=True,
                           aug_cost_factor=0.0)
    assert free["npv_total_eur"] == pytest.approx(aug["npv_market_eur"])


def test_script_reproduces_published_npvs(tmp_path):
    sys.path.insert(0, str(ROOT / "packages/forecast/scripts"))
    import run_asset_value  # noqa: E402
    r = run_asset_value.run(tmp_path)
    assert max(r["reproduces_published_npv_max_abs_diff_eur"].values()) < 1e-6
    assert (tmp_path / "ASSET_VALUE.md").exists() and (tmp_path / "asset_value.png").exists()
    # nameplate basis still ahead under every convention, but by less once the asset is credited
    g = r["warranty_basis_gain"]
    assert g["bank|marginal"]["nameplate_minus_efc_eur"] < g["bank|market_only"]["nameplate_minus_efc_eur"]
    assert all(v["nameplate_minus_efc_eur"] > 0 for v in g.values())

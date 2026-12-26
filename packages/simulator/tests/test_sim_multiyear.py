"""v0.26.0: three-year stability of Exclusive Links + dropped-child-aware candidates (paper only)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridpilot_simulator.multiyear import (
    check_windows_disjoint,
    daily_price_spread,
    regime_breakdown,
    stratified_block_bootstrap_ci,
    tercile_labels,
    walk_forward_selection,
)

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _res():
    return json.loads((BENCH / "xlinks_multiyear_sim.json").read_text())


def test_windows_disjoint_orders_and_rejects_overlap():
    w = {"b": ("2024-11-01", "2025-10-30"), "a": ("2023-11-01", "2024-10-30"), "c": ("2025-11-01", "2026-10-30")}
    assert check_windows_disjoint(w) == ["a", "b", "c"]
    with pytest.raises(ValueError, match="overlaps"):
        check_windows_disjoint({"a": ("2023-11-01", "2024-11-01"), "b": ("2024-11-01", "2025-10-30")})
    with pytest.raises(ValueError, match="end before start"):
        check_windows_disjoint({"a": ("2024-11-01", "2023-11-01")})


def test_stratified_bootstrap_matches_pooled_mean_and_is_deterministic():
    rng = np.random.default_rng(1)
    idx = pd.date_range("2024-01-01", periods=60)
    dd = {"a": pd.Series(rng.normal(1.0, 0.5, 60), index=idx), "b": pd.Series(rng.normal(1.0, 0.5, 60), index=idx)}
    r1 = stratified_block_bootstrap_ci(dd, n_boot=300, seed=3)
    r2 = stratified_block_bootstrap_ci(dd, n_boot=300, seed=3)
    pooled = pd.concat(list(dd.values()))
    assert r1["mean_diff"] == pytest.approx(pooled.mean())
    assert r1["n_days"] == 120
    assert r1 == r2
    assert r1["ci_low"] < r1["mean_diff"] < r1["ci_high"]
    assert r1["ci_low"] > 0  # clearly positive series


def test_stratified_bootstrap_mask_and_length_check():
    idx = pd.date_range("2024-01-01", periods=10)
    dd = {"a": pd.Series(np.arange(10.0), index=idx)}
    m = {"a": pd.Series([True] * 5 + [False] * 5, index=idx)}
    r = stratified_block_bootstrap_ci(dd, mask_by_window=m, n_boot=50)
    assert r["mean_diff"] == pytest.approx(2.0) and r["n_days"] == 5
    with pytest.raises(ValueError, match="length"):
        stratified_block_bootstrap_ci(dd, mask_by_window={"a": pd.Series([True] * 3)}, n_boot=10)


def test_spread_and_terciles():
    idx = pd.date_range("2025-01-01", periods=24 * 6, freq="h", tz="Europe/Berlin").tz_convert("UTC")
    price = pd.Series(np.tile(np.arange(24.0), 6) * np.repeat([1, 2, 3, 4, 5, 6], 24), index=idx)
    sp = daily_price_spread(price)
    assert len(sp) == 6
    assert sp.iloc[0] == pytest.approx(23.0) and sp.iloc[-1] == pytest.approx(138.0)
    lab = tercile_labels(sp)
    assert (lab == "vol_lo").sum() == 2 and (lab == "vol_hi").sum() == 2
    assert lab.iloc[0] == "vol_lo" and lab.iloc[-1] == "vol_hi"


def test_regime_breakdown_counts():
    idx = pd.date_range("2025-01-01", periods=9)
    d = pd.Series([1, 1, 1, 0, 0, -1, 2, 2, -2.0], index=idx)
    lab = pd.Series(["vol_lo"] * 3 + ["vol_mid"] * 3 + ["vol_hi"] * 3, index=idx)
    r = regime_breakdown({"w": d}, {"w": lab}, n_boot=50)
    assert r["vol_lo"]["mean_diff"] == pytest.approx(1.0) and r["vol_lo"]["days_better"] == 3
    assert r["vol_hi"]["days_worse"] == 1 and r["vol_hi"]["days_better"] == 2
    assert r["vol_mid"]["n_days"] == 3


def test_walk_forward_selection_uses_only_earlier_windows():
    idx = pd.date_range("2024-01-01", periods=5)
    daily = {
        "w1": {"x": pd.Series(1.0, idx), "y": pd.Series(2.0, idx)},
        "w2": {"x": pd.Series(5.0, idx), "y": pd.Series(3.0, idx)},
        "w3": {"x": pd.Series(0.0, idx), "y": pd.Series(4.0, idx)},
    }
    rows = walk_forward_selection(daily, ["w1", "w2", "w3"], ["x", "y"], baseline="x")
    assert [r["selected"] for r in rows] == ["y", "x"]  # w1 picks y; after w1+w2 x (3.0) beats y (2.5)
    assert rows[0]["selected_minus_baseline_eur_per_day"] == pytest.approx(-2.0)
    assert rows[0]["regret_eur_per_day"] == pytest.approx(2.0)
    assert rows[1]["regret_eur_per_day"] == pytest.approx(4.0)


def test_script_windows_and_pre_declared_primary():
    sys.path.insert(0, str(SCRIPTS))
    import run_xlinks_multiyear_sim as m

    order = check_windows_disjoint({w: (s, e) for w, (_, s, e) in m.WINDOWS.items()})
    assert order == ["w1_2023_24", "w2_2024_25", "w3_2025_26"]
    assert m.WINDOWS["w1_2023_24"][1] == "2023-11-01"
    assert "W1" in m.PRE_DECLARED["primary"] and "ext13+dca minus ext13" in m.PRE_DECLARED["primary"]
    assert "Paper trading only" in (SCRIPTS / "run_xlinks_multiyear_sim.py").read_text()


def test_results_flags_reproduction_and_daily_csv():
    r = _res()
    assert r["paper_trading_only"] is True and r["no_real_orders"] is True
    assert "CC BY 4.0" in r["attribution"]
    arms = pd.DataFrame(r["arms"])
    # W2 and W3 reproduce the published v0.25.0 numbers (price taker)
    def net(w, a, n=0):
        return float(arms[(arms.window == w) & (arms.arm == a) & (arms.fleet_mw == n)]["net_eur"].iloc[0])
    assert net("w2_2024_25", "ext13") == pytest.approx(72238.84, abs=0.05)
    assert net("w2_2024_25", "ext13_dca") == pytest.approx(72371.79, abs=0.05)
    assert net("w3_2025_26", "ext13") == pytest.approx(78751.91, abs=0.05)
    assert net("w3_2025_26", "ext13_dca") == pytest.approx(78940.61, abs=0.05)
    assert net("w1_2023_24", "lock") == pytest.approx(50711.85, abs=0.05)  # ML lock from gen_w1 meta
    for w, s in r["slope_proxy_linear"].items():
        assert "before" in s["sample"]
    d = pd.read_csv(BENCH / "xlinks_multiyear_sim_daily_net.csv", index_col=0, parse_dates=True)
    for w in ("w1_2023_24", "w2_2024_25", "w3_2025_26"):
        q = (d[f"{w}|ext13_dca|N=0"] - d[f"{w}|ext13|N=0"]).dropna()
        c = r["daily_net_ci"][w]["0"]["ext13_dca_minus_ext13"]
        assert abs(q.mean() - c["mean_diff"]) < 0.02
        assert len(q) == c["n_days"] if "n_days" in c else True
    assert (BENCH / "xlinks_multiyear_sim.png").stat().st_size > 20000
    assert (BENCH / "XLINKS_MULTIYEAR_SIM.md").exists()

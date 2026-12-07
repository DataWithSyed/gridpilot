"""Simulator v0.14.0: precomputed-fan replay and causal fan calibration (paper only)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_simulator.engine import SimConfig, run_simulation
from gridpilot_simulator.scenarios import Scenario


def _scenario(days=10):
    idx = pd.date_range("2026-03-02", periods=24 * days, freq="h", tz="Europe/Berlin")
    rng = np.random.default_rng(3)
    hod = np.r_[np.full(6, 40.0), np.full(6, 120.0), np.full(6, 30.0), np.full(6, 160.0)]
    px = pd.Series(np.tile(hod, days) + rng.normal(0, 25, 24 * days), index=idx)
    return Scenario(name="two_peak_noisy", kind="synthetic", prices=px, description="SYNTHETIC test days")


def _fans(scen, half_width=5.0):
    out = {}
    for d, g in scen.prices.groupby(scen.prices.index.date):
        hod = np.r_[np.full(6, 40.0), np.full(6, 120.0), np.full(6, 30.0), np.full(6, 160.0)][: len(g)]
        out[str(d)] = pd.DataFrame({"p10": hod - half_width, "p50": hod, "p90": hod + half_width}, index=g.index)
    return out


def test_precomputed_replay_is_used_and_validated():
    scen = _scenario()
    fans = _fans(scen)
    r = run_simulation(scen, SimConfig(forecast="precomputed", precomputed_fans=fans, info_set="published"))
    day = sorted(r["forecasts"])[2]
    assert r["forecasts"][day]["p50"] == pytest.approx(list(fans[day]["p50"]))
    with pytest.raises(ValueError):
        SimConfig(forecast="precomputed")
    with pytest.raises(ValueError):
        SimConfig(fan_calibration="isotonic")


def test_calibration_leaves_cost_aware_pnl_unchanged_and_widens_tight_fans():
    scen = _scenario()
    fans = _fans(scen, half_width=2.0)  # far too narrow for noise sd 25
    base = dict(forecast="precomputed", precomputed_fans=fans, info_set="published")
    raw = run_simulation(scen, SimConfig(**base))
    cal = run_simulation(scen, SimConfig(**base, fan_calibration="quantile_tracking", fan_calibration_lr=48.0))
    assert cal["pnl"]["ml_net_eur"] == pytest.approx(raw["pnl"]["ml_net_eur"])  # P50 untouched
    fc = cal["fan_calibration"]
    assert fc["n_updates"] >= 7 and fc["final_m_hi"] > 0 and fc["final_m_lo"] > 0
    last = [d for d in sorted(cal["forecasts"]) if len(cal["forecasts"][d]["p90"])][-1]
    w_cal = np.subtract(cal["forecasts"][last]["p90"], cal["forecasts"][last]["p10"]).mean()
    assert w_cal > 4.0 + 1.0


def test_calibrator_only_scores_days_that_are_public():
    scen = _scenario(days=6)
    r = run_simulation(scen, SimConfig(forecast="precomputed", precomputed_fans=_fans(scen), info_set="published",
                                       fan_calibration="quantile_tracking"))
    gates = [e["delivery_day"] for e in r["events"] if e["type"] == "gate_closure"]
    days = [p["day"] for p in r["fan_calibration"]["path"]]
    # the gate for D (12:00 on D-1) may score the fan of D-1 (its prices are public since D-2 ~12:45),
    # never the fan of D itself: so the fan of the first delivery day is scored at the second gate
    assert days == sorted(set(days)) and set(days) <= set(gates)
    assert len(days) <= len(gates)
    first_two = r["fan_calibration"]["path"][:1]
    assert first_two and first_two[0]["day"] == gates[0]


def test_cvar_fan_residual_scenarios_in_simulator():
    """v0.15.0: policy='cvar' with cvar_scenarios='fan_residual' uses the P50 + past-error set once enough days exist."""
    scen = _scenario(days=16)
    fans = _fans(scen)
    base = dict(forecast="precomputed", precomputed_fans=fans, info_set="published", policy="cvar", cvar_lambda=2.0)
    r = run_simulation(scen, SimConfig(**base, cvar_scenarios="fan_residual"))
    log = r["cvar_log"]
    assert log and log[0]["source"] == "history_fallback"
    assert any(e["source"] == "fan_residual" for e in log)
    assert r["cvar_scenarios"] == "fan_residual" and r["paper_trading_only"] is True
    h = run_simulation(scen, SimConfig(**base))
    assert h["cvar_log"] == [] and h["cvar_scenarios"] == "history"
    with pytest.raises(ValueError):
        SimConfig(cvar_scenarios="garch")


def test_anchored_bids_inf_reproduces_lock_and_learned_logs():
    """v0.16.0: anchored_bids with k = inf equals the cost-aware lock; 'learned' falls back, then logs choices."""
    scen = _scenario(days=14)
    base = dict(forecast="precomputed", precomputed_fans=_fans(scen, half_width=20.0), info_set="published")
    lock = run_simulation(scen, SimConfig(**base))
    inf = run_simulation(scen, SimConfig(**base, policy="anchored_bids", anchored_shade=float("inf")))
    assert inf["pnl"]["ml_net_eur"] == pytest.approx(lock["pnl"]["ml_net_eur"])
    tight = run_simulation(scen, SimConfig(**base, policy="anchored_bids", anchored_shade=0.0))
    thr = lambda r: float(r["actions"]["grid_in_mwh"].sum() + r["actions"]["grid_out_mwh"].sum())  # noqa: E731
    assert thr(tight) < thr(lock)
    lrn = run_simulation(scen, SimConfig(**base, policy="anchored_bids", anchored_shade="learned", anchored_min_days=3))
    log = lrn["anchored_learner_log"]
    assert log and log[0]["source"] == "lock_fallback" and any(e["source"] == "learned" for e in log)
    with pytest.raises(ValueError):
        SimConfig(policy="anchored_bids", anchored_shade="adaptive")


def test_spread_blocks_reproduce_lock_at_zero_margin_and_idle_when_unaffordable():
    """v0.17.0: linked block family on the locked schedule. Wide two-peak spreads -> every family
    clears at margin 0 (= lock); an unaffordable margin rejects every two-sided family."""
    scen = _scenario(days=10)
    base = dict(forecast="precomputed", precomputed_fans=_fans(scen), info_set="published")
    lock = run_simulation(scen, SimConfig(**base))
    sb0 = run_simulation(scen, SimConfig(**base, policy="spread_blocks", spread_margin_mult=0.0))
    log0 = sb0["spread_blocks"]["log"]
    assert log0 and all(e["outcome"] in ("both", "lock_fallback_one_sided") for e in log0)
    assert sb0["pnl"]["ml_net_eur"] == pytest.approx(lock["pnl"]["ml_net_eur"])
    big = run_simulation(scen, SimConfig(**base, policy="spread_blocks", spread_margin_mult=50.0))
    cleared = [e for e in big["spread_blocks"]["log"] if "family_surplus" in e]
    assert cleared and all(e["outcome"] != "both" for e in cleared)
    thr = lambda r: float(r["actions"]["grid_in_mwh"].sum() + r["actions"]["grid_out_mwh"].sum())  # noqa: E731
    assert thr(big) < thr(lock)
    assert any(ev["type"] == "spread_block_clearing" for ev in big["events"])
    with pytest.raises(ValueError):
        SimConfig(policy="spread_blocks", spread_margin_mult=-0.5)


def test_exclusive_links_lock_only_matches_lock_and_more_candidates_never_pick_worse_value():
    """v0.18.0: Exclusive Links. With only the lock as candidate and margin 0 on wide spreads the
    family always clears the lock cycle (= lock P&L). With six candidates the accepted value is the
    best valid candidate's, so it is never below the lock candidate's value on the same day."""
    scen = _scenario(days=10)
    base = dict(forecast="precomputed", precomputed_fans=_fans(scen), info_set="published")
    lock = run_simulation(scen, SimConfig(**base))
    x1 = run_simulation(scen, SimConfig(**base, policy="exclusive_links", spread_margin_mult=0.0,
                                        xlinks_candidates=("lock",)))
    log1 = x1["exclusive_links"]["log"]
    assert log1 and all(e["outcome"] in ("accepted", "lock_fallback_one_sided") for e in log1)
    assert x1["pnl"]["ml_net_eur"] == pytest.approx(lock["pnl"]["ml_net_eur"], abs=1e-6)
    x6 = run_simulation(scen, SimConfig(**base, policy="exclusive_links", spread_margin_mult=1.0))
    for e in x6["exclusive_links"]["log"]:
        if e.get("outcome") == "accepted":
            assert e["accepted_surplus"] >= e["values"]["lock"] - 1e-9 or "lock" not in e["values"]
    assert any(ev["type"] == "exclusive_links_clearing" for ev in x6["events"])
    with pytest.raises(ValueError):
        SimConfig(policy="exclusive_links", xlinks_candidates=("early", "late"))
    with pytest.raises(ValueError):
        SimConfig(policy="exclusive_links", xlinks_candidates=("lock", "sideways"))


def test_price_impact_settlement_identity_and_xlinks_impact_clearing():
    """v0.19.0: own-volume impact. cost_aware dispatch is unchanged by k, and its net falls by exactly
    k * sum(q^2); k = 0 reproduces the default run; exclusive_links clears on impacted prices."""
    import numpy as np

    scen = _scenario(days=10)
    base = dict(forecast="precomputed", precomputed_fans=_fans(scen), info_set="published")
    r0 = run_simulation(scen, SimConfig(**base))
    r00 = run_simulation(scen, SimConfig(**base, price_impact_eur_mwh_per_mw=0.0))
    assert r00["pnl"]["ml_net_eur"] == pytest.approx(r0["pnl"]["ml_net_eur"], abs=1e-9)
    k = 3.0
    rk = run_simulation(scen, SimConfig(**base, price_impact_eur_mwh_per_mw=k))
    a0, ak = r0["actions"], rk["actions"]
    np.testing.assert_allclose(ak["grid_in_mwh"], a0["grid_in_mwh"])
    q = (a0["grid_in_mwh"] - a0["grid_out_mwh"]).to_numpy()
    assert r0["pnl"]["ml_net_eur"] - rk["pnl"]["ml_net_eur"] == pytest.approx(k * float((q * q).sum()), rel=1e-9)
    assert rk["price_impact_eur_mwh_per_mw"] == k
    x0 = run_simulation(scen, SimConfig(**base, policy="exclusive_links"))
    xk = run_simulation(scen, SimConfig(**base, policy="exclusive_links", price_impact_eur_mwh_per_mw=50.0))
    acc0 = sum(1 for e in x0["exclusive_links"]["log"] if e.get("outcome") == "accepted")
    acck = sum(1 for e in xk["exclusive_links"]["log"] if e.get("outcome") == "accepted")
    assert acck <= acc0
    assert xk["pnl"]["ml_net_eur"] <= x0["pnl"]["ml_net_eur"] + 1e-9
    with pytest.raises(ValueError):
        SimConfig(price_impact_eur_mwh_per_mw=-0.1)

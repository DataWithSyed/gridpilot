"""v0.28.0 joint price-and-impact scenario LP."""
import numpy as np
import pandas as pd
import pytest

from gridpilot_backtest.costs import ExecutionCosts, SOURCED_COSTS, ZERO_COSTS
from gridpilot_core.battery import BatteryConfig
from gridpilot_forecast.scenario_impact_lp import (
    daily_impact_slopes, joint_scenarios, lower_tail, scenario_cash, solve_scenario_impact,
)

B = BatteryConfig()
P = np.array([10., 20., 40., 80., 120., 60.])


def energy(sol):
    return B.initial_soc * B.energy_mwh + np.cumsum(B.eta_charge * sol.charge - sol.discharge / B.eta_discharge)


def test_flat_prices_idle_with_costs():
    s = solve_scenario_impact(np.full(6, 50.), 3., B, SOURCED_COSTS, risk_weight=0)
    assert np.allclose(s.charge, 0) and np.allclose(s.discharge, 0)


@pytest.mark.parametrize("risk", [0.0, 0.5, 1.0])
def test_feasible_cyclic_schedule(risk):
    paths = np.vstack([P, P[::-1], P + 30])
    s = solve_scenario_impact(paths, [0., 3., 7.], B, SOURCED_COSTS, risk_weight=risk)
    e = energy(s)
    assert e.min() >= B.soc_min * B.energy_mwh - 1e-7
    assert e.max() <= B.soc_max * B.energy_mwh + 1e-7
    assert e[-1] == pytest.approx(B.initial_soc * B.energy_mwh)
    assert s.charge.max() <= B.power_mw + 1e-7
    assert s.discharge.max() <= B.power_mw + 1e-7
    assert not ((s.charge > 1e-6) & (s.discharge > 1e-6)).any()


def test_exact_cash_and_cost():
    costs = ExecutionCosts(fee_eur_per_mwh=1, slippage_eur_per_mwh=0.5, degradation_eur_per_mwh=2)
    v = scenario_cash(np.array([1., 0.]), np.array([0., 0.5]), np.array([[10., 100.], [10., 100.]]), [0., 4.], costs)
    # market cash 40, throughput costs 1.5 * 3.5, impact 4 * (1 + .25)
    np.testing.assert_allclose(v, [34.75, 29.75])


def test_risk_neutral_equals_mean_scenario():
    paths = np.vstack([P, P[::-1], P * 1.5])
    k = np.array([0., 2., 8.])
    w = np.array([1., 2., 1.])
    a = solve_scenario_impact(paths, k, B, SOURCED_COSTS, risk_weight=0, weights=w)
    b = solve_scenario_impact(np.average(paths, axis=0, weights=w), np.average(k, weights=w),
                              B, SOURCED_COSTS, risk_weight=0)
    assert a.objective == pytest.approx(b.objective, abs=1e-6)


def test_zero_impact_single_cycle_and_high_impact_reduces_trading():
    free = solve_scenario_impact(P, 0., B, ZERO_COSTS, risk_weight=0)
    high = solve_scenario_impact(P, 200., B, ZERO_COSTS, risk_weight=0)
    expected = 0.9 / B.eta_charge * -10 + 0.9 * B.eta_discharge * 120
    assert free.objective >= expected - 1e-6
    assert high.charge.sum() < free.charge.sum()
    assert high.objective < free.objective


def test_lower_tail_fractional_and_objective():
    assert lower_tail([-10., 0., 10., 20.], alpha=.375) == pytest.approx((-10 * .25) / .375)
    assert lower_tail([-4., 2.], alpha=1) == pytest.approx(-1.)
    paths = np.vstack([P, P[::-1], P + 30, -P])
    s = solve_scenario_impact(paths, 2., B, SOURCED_COSTS, risk_weight=.5, alpha=.25)
    exact = .5 * s.scenario_values.mean() + .5 * lower_tail(s.scenario_values, .25)
    # Piecewise model overestimates impact, so the planned objective is a lower bound.
    assert s.objective <= exact + 1e-6
    assert s.objective >= -1e-6


def test_impact_scenarios_affect_tail_objective():
    paths = np.vstack([P, P, P])
    low = solve_scenario_impact(paths, [0., 0., 0.], B, ZERO_COSTS, risk_weight=1, alpha=.34)
    high = solve_scenario_impact(paths, [0., 0., 30.], B, ZERO_COSTS, risk_weight=1, alpha=.34)
    assert high.charge.sum() < low.charge.sum()
    assert high.objective < low.objective


def _history():
    days = pd.date_range("2025-03-20", "2025-03-31", freq="D")
    forecasts, prices, slopes = {}, [], {}
    for i, d in enumerate(days):
        a = d.tz_localize("Europe/Berlin")
        b = (d + pd.Timedelta(days=1)).tz_localize("Europe/Berlin")
        idx = pd.date_range(a, b, freq="h", inclusive="left")
        key = d.strftime("%Y-%m-%d")
        forecasts[key] = pd.Series(np.full(len(idx), 50. + i), index=idx)
        prices.append(pd.Series(np.full(len(idx), 50. + i + i / 2), index=idx))
        slopes[key] = .001 * (i + 1)
    return forecasts, pd.concat(prices), pd.Series(slopes)


def test_joint_scenarios_are_causal_and_handle_dst():
    f, p, sl = _history()
    day = "2025-03-30"
    paths, k, used = joint_scenarios(day, f, p, sl, lookback_days=60, n_scenarios=4, min_days=2)
    assert paths.shape == (4, 23)
    assert used[0] == "2025-03-20" and used[-1] == "2025-03-29"
    for j, h in enumerate(used):
        i = int(h[-2:]) - 20
        np.testing.assert_allclose(paths[j], 60. + i / 2)
        assert k[j] == pytest.approx(sl[h])
    changed = p.copy()
    changed[changed.index >= pd.Timestamp(day, tz="Europe/Berlin")] += 10000
    sl2 = sl.copy()
    sl2.loc[day:] = 999
    paths2, k2, used2 = joint_scenarios(day, f, changed, sl2, n_scenarios=4, min_days=2)
    np.testing.assert_allclose(paths, paths2)
    np.testing.assert_allclose(k, k2)
    assert joint_scenarios("2025-03-22", f, p, sl) is None


def test_daily_slopes():
    idx = pd.date_range("2025-01-01", periods=48, freq="h", tz="Europe/Berlin")
    x = np.tile(np.arange(24, dtype=float) * 1000, 2)
    d = pd.DataFrame({"price": x / 1000 * 3, "load_fc": x, "solar_fc": 0.,
                      "wind_onshore_fc": 0., "wind_offshore_fc": 0.}, index=idx)
    d.iloc[24:, d.columns.get_loc("price")] *= -1
    s = daily_impact_slopes(d)
    assert s.tolist() == pytest.approx([.003, 0.])


@pytest.mark.parametrize("kwargs", [
    {"risk_weight": 1.5}, {"alpha": 0}, {"segments": 0}, {"weights": [-1, 1]},
])
def test_invalid_options(kwargs):
    with pytest.raises(ValueError):
        solve_scenario_impact(np.vstack([P, P]), 1., B, SOURCED_COSTS, **kwargs)


def test_negative_impact_rejected():
    with pytest.raises(ValueError):
        solve_scenario_impact(P, -1., B, SOURCED_COSTS)



# --- v0.29.0 ablation inputs -------------------------------------------------
from gridpilot_forecast.scenario_impact_lp import ABLATION_ARMS, ablation_inputs  # noqa: E402

F50 = np.array([50., 40., 60., 90.])
PATHS = np.array([[55., 42., 70., 95.], [45., 44., 66., 91.], [59., 36., 62., 99.]])
SL = np.array([0.002, 0.004, 0.006])


def test_ablation_inputs_definitions():
    p, k = ablation_inputs("p50_fixed", F50, PATHS, SL, 0.003)
    assert np.allclose(p, F50) and k == 0.003
    p, k = ablation_inputs("bias_level", F50, PATHS, SL, 0.003)
    assert np.allclose(p - F50, (PATHS - F50).mean()) and k == 0.003
    p, k = ablation_inputs("bias_hourly", F50, PATHS, SL, 0.003)
    assert np.allclose(p, PATHS.mean(axis=0)) and k == 0.003
    p, k = ablation_inputs("slope_recent", F50, PATHS, SL, 0.003)
    assert np.allclose(p, F50) and k == pytest.approx(0.004)
    p, k = ablation_inputs("neutral", F50, PATHS, SL, 0.003)
    assert np.allclose(p, PATHS.mean(axis=0)) and k == pytest.approx(0.004)
    assert ABLATION_ARMS == ("p50_fixed", "bias_level", "bias_hourly", "slope_recent", "neutral")


def test_ablation_inputs_errors_and_copy():
    with pytest.raises(ValueError):
        ablation_inputs("cvar", F50, PATHS, SL, 0.003)
    with pytest.raises(ValueError):
        ablation_inputs("bias_hourly", F50, PATHS[:, :3], SL, 0.003)
    p, _ = ablation_inputs("p50_fixed", F50, PATHS, SL, 0.003)
    p[0] = -1
    assert F50[0] == 50.


def test_neutral_ablation_matches_v028_risk_neutral_lp():
    p, k = ablation_inputs("neutral", F50, PATHS, SL, 0.003)
    a = solve_scenario_impact(p, k * 1000, B, SOURCED_COSTS, risk_weight=0)
    b = solve_scenario_impact(PATHS, SL * 1000, B, SOURCED_COSTS, risk_weight=0)
    va = scenario_cash(a.charge, a.discharge, PATHS, SL * 1000, SOURCED_COSTS).mean()
    vb = scenario_cash(b.charge, b.discharge, PATHS, SL * 1000, SOURCED_COSTS).mean()
    # the risk-neutral joint LP with a linear-in-k quadratic penalty equals the mean-input LP in expectation
    assert va == pytest.approx(vb, abs=1e-6)


def test_level_shift_irrelevant_without_impact_or_losses():
    cfg = BatteryConfig(eta_charge=1.0, eta_discharge=1.0)
    a = solve_scenario_impact(F50, 0.0, cfg, ZERO_COSTS, risk_weight=0)
    b = solve_scenario_impact(F50 + 25.0, 0.0, cfg, ZERO_COSTS, risk_weight=0)
    # lossless, cyclic: sum(discharge - charge) = 0, so a constant shift leaves every schedule's value unchanged
    assert float((b.discharge - b.charge).sum()) == pytest.approx(0.0, abs=1e-7)
    va = scenario_cash(a.charge, a.discharge, F50, 0.0, ZERO_COSTS)[0]
    vb = scenario_cash(b.charge, b.discharge, F50, 0.0, ZERO_COSTS)[0]
    assert vb == pytest.approx(va, abs=1e-6)

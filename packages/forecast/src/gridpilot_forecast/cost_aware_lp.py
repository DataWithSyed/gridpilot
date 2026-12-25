"""Cost-aware paper dispatch LP (fees, slippage, degradation in the objective).

Paper trading only — never places real orders. Strategies re-optimise under
``ExecutionCosts`` rather than applying costs only after fills.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from gridpilot_backtest.costs import ExecutionCosts
from gridpilot_core.battery import BatteryConfig, BatteryState
from gridpilot_core.strategy import Decision

try:
    from gridpilot_forecast.forecaster import WalkForwardQuantileForecast
except Exception:  # pragma: no cover
    WalkForwardQuantileForecast = None  # type: ignore


def cycle_addend_eur_per_mwh(costs: ExecutionCosts) -> float:
    """Per-MWh addend on both charge and discharge sides of the LP objective."""
    return float(
        costs.fee_eur_per_mwh + costs.slippage_eur_per_mwh + costs.degradation_eur_per_mwh
    )


THROUGHPUT_TIEBREAK_EUR_PER_MWH = 1e-4  # breaks zero-profit cycle degeneracy in water-value LPs


def _with_terminal_value(c_obj: np.ndarray, T: int, battery: BatteryConfig, tv: float) -> np.ndarray:
    """Subtract ``tv * E_end`` from a [charge | discharge] LP cost vector.

    E_end = E_0 + sum(eta_c * g_in) - sum(g_out / eta_d), so each charged MWh
    earns ``tv * eta_c`` and each discharged MWh gives up ``tv / eta_d``.
    """
    tv = float(tv)
    if tv == 0.0:
        return c_obj
    c = c_obj.copy()
    c[:T] -= tv * battery.eta_charge
    c[T:] += tv / battery.eta_discharge
    return c


def solve_day_lp_with_costs(
    prices: pd.Series,
    battery: BatteryConfig,
    state: BatteryState,
    costs: ExecutionCosts,
    *,
    dt_h: float = 1.0,
    note: str = "cost_aware_lp",
    throughput_penalty: float = 0.0,
    terminal_value_eur_mwh: float = 0.0,
    max_throughput_mwh: float | None = None,
    max_discharge_mwh: float | None = None,
    impact_eur_mwh_per_mw: float = 0.0,
    impact_segments: int = 8,
    forbid_discharge_at=None,
) -> dict[pd.Timestamp, Decision]:
    """Daily LP with buy/sell worsened by fee + slippage + degradation.

    Objective (minimise):
    sum_t  grid_in_t  * (price_t + add) + grid_out_t * (-price_t + add)
    where add = fee + slippage + degradation (€/MWh). BatteryConfig.degradation
    is *not* added again — pass costs.degradation_eur_per_mwh instead.
    ``throughput_penalty`` is an optional tiny addend used by water-value
    plans to break zero-profit cycle ties; default 0 leaves the locked
    schedule unchanged.
    ``terminal_value_eur_mwh`` credits energy left in the battery at the end
    of the horizon (inter-day water value, €/MWh of stored energy); the
    default 0 keeps the published end-of-day-has-no-value convention.
    ``max_throughput_mwh`` adds one hard constraint ``sum_t (grid_in_t +
    grid_out_t) <= max_throughput_mwh`` (a warranty EFC budget for the day,
    EFC = throughput / (2 * energy_mwh)). ``None`` (default) leaves the LP
    unchanged; values below 0 are treated as 0 (no trading).
    ``max_discharge_mwh`` (added v0.10.0) caps ``sum_t grid_out_t`` instead: the
    form of a warranty written as discharged energy against nameplate capacity.
    ``None`` (default) leaves the LP unchanged.
    ``impact_eur_mwh_per_mw`` (added v0.20.0, paper only) plans against the unit's own linear price
    impact k (EUR/MWh per MW, see ``price_impact``): the cash of hour t falls by k q_t^2 dt. The convex
    quadratic is added as an exact piecewise-linear upper envelope with ``impact_segments`` equal
    segments per direction and hour (exact at the breakpoints, over-states the cost between them by at
    most k w^2 / 4 per hour for segment width w). Charging and discharging are penalised separately,
    ``forbid_discharge_at`` (v0.25.0) is an optional iterable of timestamps whose discharge
    variable is fixed to 0 (used to re-plan a candidate without sell children that are expected
    to be out of the money); ``None`` (default) leaves the LP unchanged.
    which equals k q^2 whenever the LP does not charge and discharge in the same hour. 0 (default)
    leaves the LP unchanged.
    """
    prices = prices.astype(float)
    T = len(prices)
    if T == 0:
        return {}
    # v0.21.0: k may be a per-hour sequence (slope by residual-load bucket); a scalar keeps v0.20.0.
    if np.isscalar(impact_eur_mwh_per_mw):
        k_imp = float(impact_eur_mwh_per_mw)
        k_vec = None
    else:
        k_vec = np.asarray(impact_eur_mwh_per_mw, float)
        if len(k_vec) != T:
            raise ValueError("impact_eur_mwh_per_mw sequence must have one value per hour")
        k_imp = float(k_vec.max()) if len(k_vec) else 0.0
    if k_imp < 0 or int(impact_segments) < 1 or (k_vec is not None and (k_vec < 0).any()):
        raise ValueError("impact_eur_mwh_per_mw must be >= 0 and impact_segments >= 1")
    n = 2 * T
    c_price = prices.to_numpy()
    add = cycle_addend_eur_per_mwh(costs) + float(throughput_penalty)
    c_obj = _with_terminal_value(
        np.concatenate([c_price + add, -c_price + add]), T, battery, terminal_value_eur_mwh
    )
    e0 = state.soc * battery.energy_mwh
    e_min = battery.soc_min * battery.energy_mwh
    e_max = battery.soc_max * battery.energy_mwh
    emax = battery.power_mw * dt_h
    bounds = [(0.0, emax)] * T + [(0.0, emax)] * T
    # v0.25.0: optional hours where discharge is not allowed (dropped-child-aware candidates).
    # None (default) leaves the LP unchanged.
    forbid_idx: set = set()
    if forbid_discharge_at is not None:
        forbid_set = {pd.Timestamp(t) for t in forbid_discharge_at}
        for i, ts in enumerate(prices.index):
            if pd.Timestamp(ts) in forbid_set:
                bounds[T + i] = (0.0, 0.0)
                forbid_idx.add(i)
    A_ub = []
    b_ub = []
    eta_c = battery.eta_charge
    eta_d = battery.eta_discharge
    for t in range(T):
        row_hi = np.zeros(n)
        row_lo = np.zeros(n)
        for k in range(t + 1):
            row_hi[k] = eta_c
            row_hi[T + k] = -1.0 / eta_d
            row_lo[k] = -eta_c
            row_lo[T + k] = 1.0 / eta_d
        A_ub.append(row_hi)
        b_ub.append(e_max - e0)
        A_ub.append(row_lo)
        b_ub.append(-(e_min - e0))
    if max_throughput_mwh is not None:
        A_ub.append(np.ones(n))
        b_ub.append(max(0.0, float(max_throughput_mwh)))
    if max_discharge_mwh is not None:
        row = np.zeros(n)
        row[T:] = 1.0
        A_ub.append(row)
        b_ub.append(max(0.0, float(max_discharge_mwh)))
    if k_imp > 0:
        res, x = _solve_with_impact(c_obj, np.asarray(A_ub), np.asarray(b_ub), emax,
                                    k_imp if k_vec is None else k_vec, int(impact_segments), dt_h,
                                    forbid_discharge_idx=forbid_idx)
    else:
        res = linprog(c_obj, A_ub=np.asarray(A_ub), b_ub=np.asarray(b_ub), bounds=bounds, method="highs")
        x = res.x if res.success else None
    plan: dict[pd.Timestamp, Decision] = {}
    if not res.success:
        for ts in prices.index:
            plan[ts] = Decision(note=f"lp_fail:{res.message}")
        return plan
    scale = 1.0 / dt_h if dt_h > 0 else 0.0
    for i, ts in enumerate(prices.index):
        plan[ts] = Decision(
            charge_mw=float(x[i]) * scale,
            discharge_mw=float(x[T + i]) * scale,
            note=note,
        )
    return plan




def impact_segment_costs(emax_mwh: float, k: float, segments: int, dt_h: float = 1.0) -> tuple[float, np.ndarray]:
    """Segment width (MWh) and marginal impact cost per MWh of each segment for k q^2 dt, q = x / dt."""
    w = float(emax_mwh) / int(segments)
    s = np.arange(int(segments))
    return w, float(k) * (2 * s + 1) * w / float(dt_h)


def _solve_with_impact(c_obj, A_ub, b_ub, emax, k, segments, dt_h, forbid_discharge_idx=()):
    """Expand every grid_in / grid_out variable into ``segments`` pieces with rising impact cost."""
    n = len(c_obj)
    owner = np.repeat(np.arange(n), segments)  # expanded var -> original var
    if np.isscalar(k):
        w, seg_cost = impact_segment_costs(emax, k, segments, dt_h)
        extra = np.tile(seg_cost, n)
    else:  # per-hour k: variable order is grid_in[0..T), grid_out[0..T)
        kv = np.asarray(k, float)
        T = n // 2
        parts = [impact_segment_costs(emax, kv[i % T], segments, dt_h) for i in range(n)]
        w = parts[0][0]
        extra = np.concatenate([pc for _, pc in parts])
    c_exp = np.asarray(c_obj, float)[owner] + extra
    A_exp = A_ub[:, owner] if len(A_ub) else A_ub
    bounds_exp = [(0.0, w)] * (n * segments)
    T_imp = n // 2
    for i in forbid_discharge_idx:  # v0.25.0: all segments of a forbidden discharge hour
        for sg in range(int(segments)):
            bounds_exp[(T_imp + i) * int(segments) + sg] = (0.0, 0.0)
    res = linprog(c_exp, A_ub=A_exp, b_ub=b_ub, bounds=bounds_exp, method="highs")
    x = np.bincount(owner, weights=res.x, minlength=n) if res.success else None
    return res, x


def day_lp_objective(
    prices: pd.Series,
    battery: BatteryConfig,
    soc: float,
    costs: ExecutionCosts,
    *,
    dt_h: float = 1.0,
    throughput_penalty: float = THROUGHPUT_TIEBREAK_EUR_PER_MWH,
    terminal_value_eur_mwh: float = 0.0,
) -> float | None:
    """Return the cost-aware LP objective (lower is more paper cash), or None on failure.

    Objective is ``sum_t g_in (π+a) + g_out (-π+a)`` plus a tiny throughput
    penalty that breaks zero-profit cycle degeneracy. The 1e-4 €/MWh default
    is well inside finite-difference tolerance. Used for water values.
    With ``terminal_value_eur_mwh`` > 0 the objective is
    ``-(cash + terminal_value * E_end)``, including the stored-energy term
    for the starting energy, so finite differences in SoC stay consistent.
    """
    prices = prices.astype(float)
    tv = float(terminal_value_eur_mwh)
    soc = float(min(max(soc, battery.soc_min), battery.soc_max))
    T = len(prices)
    if T == 0:
        return -tv * soc * battery.energy_mwh
    n = 2 * T
    c_price = prices.to_numpy()
    add = cycle_addend_eur_per_mwh(costs) + float(throughput_penalty)
    c_obj = _with_terminal_value(np.concatenate([c_price + add, -c_price + add]), T, battery, tv)
    e0 = soc * battery.energy_mwh
    e_min = battery.soc_min * battery.energy_mwh
    e_max = battery.soc_max * battery.energy_mwh
    emax = battery.power_mw * dt_h
    bounds = [(0.0, emax)] * T + [(0.0, emax)] * T
    A_ub = []
    b_ub = []
    eta_c = battery.eta_charge
    eta_d = battery.eta_discharge
    for t in range(T):
        row_hi = np.zeros(n)
        row_lo = np.zeros(n)
        for k in range(t + 1):
            row_hi[k] = eta_c
            row_hi[T + k] = -1.0 / eta_d
            row_lo[k] = -eta_c
            row_lo[T + k] = 1.0 / eta_d
        A_ub.append(row_hi)
        b_ub.append(e_max - e0)
        A_ub.append(row_lo)
        b_ub.append(-(e_min - e0))
    res = linprog(c_obj, A_ub=np.asarray(A_ub), b_ub=np.asarray(b_ub), bounds=bounds, method="highs")
    if not res.success:
        return None
    return float(res.fun) - tv * e0


def arriving_soc_path(
    plan: dict[pd.Timestamp, Decision],
    prices: pd.Series,
    battery: BatteryConfig,
    soc0: float,
    *,
    dt_h: float = 1.0,
) -> pd.Series:
    """SoC at the *start* of each hour under a locked plan (before that hour's fill)."""
    soc = float(soc0)
    rows = []
    eta_c = battery.eta_charge
    eta_d = battery.eta_discharge
    for ts in prices.index:
        rows.append(soc)
        d = plan.get(ts, Decision())
        # energy change uses the planned MW (clipped later in settlement; here the LP is feasible)
        gin = max(0.0, float(d.charge_mw)) * dt_h
        gout = max(0.0, float(d.discharge_mw)) * dt_h
        e = soc * battery.energy_mwh + eta_c * gin - gout / eta_d
        soc = min(max(e / battery.energy_mwh, battery.soc_min), battery.soc_max)
    return pd.Series(rows, index=prices.index, dtype=float)


def water_value_on_path(
    prices: pd.Series,
    battery: BatteryConfig,
    soc0: float,
    costs: ExecutionCosts,
    *,
    dt_h: float = 1.0,
    soc_delta: float = 0.02,
    terminal_value_eur_mwh: float = 0.0,
) -> pd.Series:
    """Hourly opportunity cost of stored energy (€/MWh of SoC energy) on a price path.

    At each hour ``t``, this is a finite-difference of *subsequent-hour*
    cost-aware LP cash (hours ``t+1, t+2, …``) with respect to energy on hand
    at the start of ``t``. Hour ``t`` itself is excluded so a shoulder hour is
    not treated as its own refill opportunity when deciding whether to sell.
    The arriving SoC comes from the same-path locked plan (with a tiny
    throughput tie-break). Energy left at the end of the horizon has no
    terminal value by default (same convention as the daily LP), so the last
    hour's water value is 0 and any sale above the cycle addend is reserved.
    ``terminal_value_eur_mwh`` sets an inter-day value for energy left at the
    end of the path; the last hour's water value is then that value.
    """
    tv = float(terminal_value_eur_mwh)
    prices = prices.astype(float)
    if len(prices) == 0:
        return pd.Series(dtype=float)
    st = BatteryState(soc=float(min(max(soc0, battery.soc_min), battery.soc_max)))
    plan = solve_day_lp_with_costs(
        prices, battery, st, costs, dt_h=dt_h, note="water_value_plan",
        throughput_penalty=THROUGHPUT_TIEBREAK_EUR_PER_MWH,
        terminal_value_eur_mwh=tv,
    )
    arrive = arriving_soc_path(plan, prices, battery, st.soc, dt_h=dt_h)
    ds = float(soc_delta)
    if ds <= 0:
        raise ValueError("soc_delta must be positive")
    vals = []
    for t, ts in enumerate(prices.index):
        rem = prices.iloc[t + 1 :]
        if len(rem) == 0:
            vals.append(tv)
            continue
        s = float(arrive.iloc[t])
        step = ds
        if s + step > battery.soc_max + 1e-12:
            step = -ds
        if s + step < battery.soc_min - 1e-12 or s + step > battery.soc_max + 1e-12:
            vals.append(0.0)
            continue
        f0 = day_lp_objective(rem, battery, s, costs, dt_h=dt_h, terminal_value_eur_mwh=tv)
        f1 = day_lp_objective(rem, battery, s + step, costs, dt_h=dt_h, terminal_value_eur_mwh=tv)
        dE = step * battery.energy_mwh
        if f0 is None or f1 is None or abs(dE) < 1e-12:
            vals.append(0.0)
            continue
        # cash = -objective; water value = d cash / d energy
        vals.append(-(f1 - f0) / dE)
    return pd.Series(vals, index=prices.index, dtype=float)


@dataclass
class CostAwareForecastDrivenLP:
    """Forecast-driven LP that re-optimises under ExecutionCosts (paper only)."""

    name: str = "cost_aware_forecast_driven_lp"
    dt_h: float = 1.0
    forecast: object | None = None
    price_quantile: float = 0.50
    costs: ExecutionCosts = field(default_factory=ExecutionCosts)
    reoptimize_each_hour: bool = True
    _plan: dict[pd.Timestamp, Decision] | None = field(default=None, repr=False)
    _plan_day: str | None = field(default=None, repr=False)

    def decide(
        self,
        *,
        ts: pd.Timestamp,
        price: float,
        history: pd.Series,
        battery: BatteryConfig,
        state: BatteryState,
        remaining_day_prices: pd.Series | None = None,
    ) -> Decision:
        _ = price
        if remaining_day_prices is None or remaining_day_prices.empty:
            return Decision(note="no_day_prices")
        if self.forecast is None:
            raise ImportError("forecast object is required for CostAwareForecastDrivenLP")
        day_key = str(ts.tz_convert("Europe/Berlin").date()) if ts.tzinfo else str(pd.Timestamp(ts).date())
        need = self.reoptimize_each_hour or self._plan is None or self._plan_day != day_key
        if need:
            fc = self.forecast.forecast_day(history, remaining_day_prices.index)
            q = self.price_quantile
            if q not in fc:
                q = min(fc.keys(), key=lambda k: abs(k - self.price_quantile))
            path = fc[q].copy()
            path.iloc[0] = float(history.iloc[-1]) if len(history) else float(price)
            self._plan = solve_day_lp_with_costs(
                path, battery, state, self.costs, dt_h=self.dt_h, note="cost_aware_lp"
            )
            self._plan_day = day_key
        return self._plan.get(ts, Decision(note="unplanned_hour"))


@dataclass
class CostAwarePerfectForesightDaily:
    """Oracle daily LP with ExecutionCosts in the objective (not tradeable)."""

    name: str = "cost_aware_perfect_foresight_daily"
    dt_h: float = 1.0
    costs: ExecutionCosts = field(default_factory=ExecutionCosts)
    _plan: dict[pd.Timestamp, Decision] | None = field(default=None, repr=False)
    _plan_day: str | None = field(default=None, repr=False)

    def decide(
        self,
        *,
        ts: pd.Timestamp,
        price: float,
        history: pd.Series,
        battery: BatteryConfig,
        state: BatteryState,
        remaining_day_prices: pd.Series | None = None,
    ) -> Decision:
        _ = history, price
        if remaining_day_prices is None or remaining_day_prices.empty:
            return Decision(note="no_day_prices")
        day_key = str(ts.tz_convert("Europe/Berlin").date()) if ts.tzinfo else str(pd.Timestamp(ts).date())
        if self._plan is None or self._plan_day != day_key:
            self._plan = solve_day_lp_with_costs(
                remaining_day_prices,
                battery,
                state,
                self.costs,
                dt_h=self.dt_h,
                note="cost_aware_pf",
            )
            self._plan_day = day_key
        return self._plan.get(ts, Decision(note="unplanned_hour"))


@dataclass
class MLCostAwareForecastDrivenLP:
    """ML forecast + cost-aware LP (fees/slippage/degradation in the objective)."""

    name: str = "ml_cost_aware_forecast_driven_lp"
    dt_h: float = 1.0
    lookback_days: int = 90
    refit_every_days: int = 7
    price_quantile: float = 0.50
    use_fundamentals: bool = True
    calibrate: bool = True
    calibrator_kind: str = "rolling"
    mondrian_mode: str = "rl_daily"
    fundamentals: dict | None = field(default=None, repr=False)
    costs: ExecutionCosts = field(default_factory=ExecutionCosts)
    _inner: CostAwareForecastDrivenLP | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if WalkForwardQuantileForecast is None:
            raise ImportError("WalkForwardQuantileForecast is required")
        fc = WalkForwardQuantileForecast(
            lookback_days=self.lookback_days,
            refit_every_days=self.refit_every_days,
            use_fundamentals=self.use_fundamentals,
            calibrate=self.calibrate,
            calibrator_kind=self.calibrator_kind,
            mondrian_mode=self.mondrian_mode,
            fundamentals=self.fundamentals,
        )
        self._inner = CostAwareForecastDrivenLP(
            name=self.name,
            dt_h=self.dt_h,
            forecast=fc,
            price_quantile=self.price_quantile,
            costs=self.costs,
        )

    def decide(self, **kwargs):
        return self._inner.decide(**kwargs)

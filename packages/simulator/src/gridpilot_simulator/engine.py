"""No-lookahead paper replay engine.

At each tick the agent sees only information that would have been available
then. Day-ahead schedules for delivery day D are locked at 12:00 Europe/Berlin
on D-1 (gate closure) using a forecast built on history strictly before that
instant. Realised DA prices for day D are used only at settlement, never as
inputs to that day's schedule. Perfect-foresight is computed only as a labelled
oracle baseline.

Paper trading only — this module never places or routes real orders.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable

import numpy as np
import pandas as pd

from gridpilot_backtest.costs import SOURCED_COSTS, ExecutionCosts, apply_costs_to_actions
from gridpilot_core.battery import BatteryConfig, BatteryState, apply_dispatch
from gridpilot_core.risk import RiskLimits, RiskManager
from gridpilot_core.strategy import Decision, ThresholdArbitrage
from gridpilot_forecast.cost_aware_lp import solve_day_lp_with_costs, water_value_on_path
from gridpilot_forecast.block_orders import apply_outcome, build_spread_family, clear_linked_pair
from gridpilot_forecast.exclusive_links import (THROUGHPUT_CAP_EFC, DEFAULT_CANDIDATES, apply_exclusive_outcome,
                                                expected_dropped_sell_hours, plan_signature,
                                                build_exclusive_links, candidate_price_paths, clear_exclusive_links,
                                                resolve_candidates)
from gridpilot_forecast.xlinks_pruning import CausalCandidatePruner, values_with_duplicates
from gridpilot_forecast.xlinks_scenario_drop import scenario_below_floor_probability, scenario_drop_hours
from gridpilot_forecast.fill_learning import DEFAULT_SHADE_GRID, FillLearner, build_shaded_anchored_curves
from gridpilot_forecast.bid_curves import build_curves_for_day, build_water_value_curves_for_day, rolling_hod_quantiles
from gridpilot_forecast.cvar_lp import fan_residual_scenarios, historical_day_scenarios, solve_day_lp_cvar
from gridpilot_forecast.degradation import BUDGET_MODES, WARRANTY_BASES, WARRANTY_RESETS, EfcBudget, lp_caps
from gridpilot_forecast.fan_calibration import CALIBRATIONS, make_calibrator
from gridpilot_forecast.forecast_correction import ForecastCorrector
from gridpilot_forecast.gate_forecast import INFO_SETS, MLGateForecaster, delivery_start_for_gate, published_history
from gridpilot_forecast.intraday import IntradayLayerConfig, reoptimize_after_da
from gridpilot_simulator.clock import (
    SimClock,
    as_berlin,
    delivery_day,
    gate_closure_for,
    is_da_publication_tick,
    is_gate_closure_tick,
)
from gridpilot_simulator.scenarios import Scenario

FORECASTS = ("climatology", "rolling90", "ml", "precomputed")
POLICIES = ("cost_aware", "quantile_bids", "water_value_bids", "cvar", "id_reopt", "anchored_bids", "spread_blocks", "exclusive_links")
EFC_BUDGETS = ("none", *BUDGET_MODES)

# Match the paper 1 MW / 2 MWh agent used in backtests.
DEFAULT_DRAWDOWN_EUR = 20_000.0
DEFAULT_CYCLES_PER_DAY = 2.0


def _net_decision(charge_mw: float, discharge_mw: float) -> tuple[float, float]:
    """Net simultaneous charge and discharge (the LP can return both at negative prices).

    Same convention as ``settle_locked_schedule`` in the backtests; without it a full
    historical year crashed in ``apply_dispatch`` (fixed in v0.10.0).
    """
    ch, dh = max(0.0, float(charge_mw)), max(0.0, float(discharge_mw))
    if ch > 1e-9 and dh > 1e-9:
        return (ch - dh, 0.0) if ch >= dh else (0.0, dh - ch)
    return ch, dh


def _to_berlin_series(s: pd.Series) -> pd.Series:
    out = s.copy()
    out.index = pd.DatetimeIndex([as_berlin(t) for t in out.index])
    return out


def _project_soc(plan: dict, ts: pd.Timestamp, battery: BatteryConfig, state: BatteryState) -> BatteryState:
    """SoC the locked plan of the current delivery day reaches at midnight (plan only, no prices)."""
    st = BatteryState(soc=state.soc)
    today = delivery_day(ts).date()
    for t in sorted(k for k in plan if k >= ts and delivery_day(k).date() == today):
        ch, dh = _net_decision(plan[t].charge_mw, plan[t].discharge_mw)
        st, _, _ = apply_dispatch(battery, st, charge_mw=ch, discharge_mw=dh, dt_h=1.0)
    return BatteryState(soc=st.soc)


def _hour_climatology(history: pd.Series, hours: pd.DatetimeIndex, bias: float = 0.0) -> pd.DataFrame:
    """P10/P50/P90 from hour-of-day residuals. Uses *history only* (no lookahead)."""
    hist = history.dropna()
    if hist.empty:
        p50 = pd.Series(0.0, index=hours)
        return pd.DataFrame({"p10": p50 - 10, "p50": p50, "p90": p50 + 10})
    h = hist.copy()
    h.index = pd.DatetimeIndex(h.index)
    by_hour = h.groupby(h.index.tz_convert("Europe/Berlin").hour if h.index.tz is not None else h.index.hour)
    p50_map = by_hour.median()
    resid = h - h.index.map(lambda t: float(p50_map.get(as_berlin(t).hour, h.median())))
    lo = float(np.nanquantile(resid.to_numpy(float), 0.10)) if len(resid) else -10.0
    hi = float(np.nanquantile(resid.to_numpy(float), 0.90)) if len(resid) else 10.0
    default = float(h.median())
    p50 = pd.Series([float(p50_map.get(as_berlin(t).hour, default)) + bias for t in hours], index=hours)
    return pd.DataFrame({"p10": p50 + lo, "p50": p50, "p90": p50 + hi})


def _k_series(cfg) -> pd.Series:
    ks = cfg.price_impact_series
    ks = ks if isinstance(ks, pd.Series) else pd.Series(ks)
    if ks.index.tz is None:
        ks = ks.copy()
        ks.index = pd.to_datetime(ks.index, utc=True)
    return ks.astype(float)


def _k_at(cfg, ts) -> float:
    ks = _k_series(cfg)
    t = pd.Timestamp(ts)
    if t in ks.index and np.isfinite(ks.loc[t]):
        v = ks.loc[t]
        return float(v.iloc[0] if isinstance(v, pd.Series) else v)
    # compare in UTC if tz differs
    tu = t.tz_convert("UTC") if t.tzinfo is not None else t
    ksu = ks.copy()
    ksu.index = ksu.index.tz_convert("UTC") if ksu.index.tz is not None else ksu.index
    if tu in ksu.index and np.isfinite(ksu.loc[tu]):
        v = ksu.loc[tu]
        return float(v.iloc[0] if isinstance(v, pd.Series) else v)
    return float(ks.mean())


def _k_hours(cfg, hours) -> np.ndarray:
    return np.array([_k_at(cfg, t) for t in hours], float)


def _dropped_child_aware_plans(cand_plans, fan_d, hours, batt, start, lp_costs, caps, imp, cfg):
    """v0.25.0: re-optimise candidates that rely on sell children expected to be out of the money.

    For each candidate, discharge hours whose own ex-ante price path is below the sell floor are
    treated as sell children that will be rejected. The candidate is re-solved on the same path with
    discharge forbidden there (same costs, caps and impact settings), repeatedly if the new plan
    discharges in further below-floor hours. Candidates without such hours are returned unchanged.
    Ex-ante only: no realised delivery-day price is used. Paper trading only.
    """
    paths = candidate_price_paths(fan_d, tuple(cand_plans))
    out, log = {}, []
    for cname, plan in cand_plans.items():
        path = paths[cname]
        forbidden: list = []
        cur = plan
        for _ in range(len(hours) + 1):
            bad = [t for t in expected_dropped_sell_hours(cur, path, cfg.spread_sell_floor) if t not in forbidden]
            if not bad:
                break
            forbidden.extend(bad)
            extra = ({"max_throughput_mwh": 2.0 * THROUGHPUT_CAP_EFC[cname] * batt.energy_mwh}
                     if cname in THROUGHPUT_CAP_EFC else caps)
            cur = solve_day_lp_with_costs(path, batt, start, lp_costs, dt_h=1.0,
                                          note=f"sim_xlinks_{cname}_dca", forbid_discharge_at=forbidden, **extra, **imp)
        out[cname] = cur
        if forbidden:
            log.append({"candidate": cname, "expected_dropped_hours": [str(t) for t in forbidden],
                        "changed": plan_signature(cur, hours) != plan_signature(plan, hours)})
    return out, log


def _scenario_drop_plans(cand_plans, fan_d, hours, batt, start, lp_costs, caps, imp, cfg, scenarios):
    """v0.27.0: dropped-child handling for sell children dropped despite a forecast above the floor.

    Starts from the v0.25.0 rule (discharge hours whose own ex-ante path is below the sell floor) and adds
    discharge hours whose fan-residual scenario probability of a realised price below the sell floor is at
    least ``cfg.xlinks_scenario_drop_threshold``. Flagged hours get discharge forbidden and the candidate is
    re-optimised on its own path, repeatedly if the new plan discharges in further flagged hours. With no
    scenarios (fewer than the minimum past days) this reduces exactly to the v0.25.0 rule. Ex-ante only.
    """
    paths = candidate_price_paths(fan_d, tuple(cand_plans))
    p50 = fan_d["p50"].astype(float)
    thr = float(cfg.xlinks_scenario_drop_threshold)
    out, log = {}, []
    for cname, plan in cand_plans.items():
        path = paths[cname]
        prob = scenario_below_floor_probability(path, p50, scenarios, cfg.spread_sell_floor)
        forbidden: list = []
        extra_flagged: list = []
        cur = plan
        for _ in range(len(hours) + 1):
            base = expected_dropped_sell_hours(cur, path, cfg.spread_sell_floor)
            scen = scenario_drop_hours(cur, prob, thr) if scenarios else []
            bad = [t for t in dict.fromkeys(list(base) + list(scen)) if t not in forbidden]
            if not bad:
                break
            extra_flagged.extend(t for t in bad if t not in base)
            forbidden.extend(bad)
            extra = ({"max_throughput_mwh": 2.0 * THROUGHPUT_CAP_EFC[cname] * batt.energy_mwh}
                     if cname in THROUGHPUT_CAP_EFC else caps)
            cur = solve_day_lp_with_costs(path, batt, start, lp_costs, dt_h=1.0,
                                          note=f"sim_xlinks_{cname}_sdp", forbid_discharge_at=forbidden, **extra, **imp)
        out[cname] = cur
        if forbidden:
            log.append({"candidate": cname, "forbidden_hours": [str(t) for t in forbidden],
                        "scenario_only_hours": [str(t) for t in extra_flagged],
                        "changed": plan_signature(cur, hours) != plan_signature(plan, hours)})
    return out, log


@dataclass
class SimConfig:
    speed: float = 0.0
    seed: int = 0
    costs: ExecutionCosts = field(default_factory=lambda: SOURCED_COSTS)
    battery: BatteryConfig | None = None
    risk: RiskLimits | None = None
    forecast_bias: float = 0.0  # used by forecast_failure
    on_tick: Callable[[dict[str, Any]], None] | None = None
    paper_trading_only: bool = True
    policy: str = "cost_aware"  # cost_aware | quantile_bids | water_value_bids | cvar | id_reopt
    cvar_lambda: float = 2.0
    # v0.15.0: scenario set of the CVaR policy. "history" = last 60 realised days mapped onto today's hours
    # (pre-0.15 behaviour, ignores the forecast); "fan_residual" = today's P50 + the forecaster's own errors on
    # the last 60 public delivery days (integrates the ML fan with the cost-aware CVaR LP).
    cvar_scenarios: str = "history"
    # v0.16.0: policy="anchored_bids" bids the locked P50 schedule with fan-scaled limits
    # (charge limit P50 + k (P90 - P50), discharge limit P50 - k (P50 - P10)); k = inf is the lock.
    # anchored_shade = a number (fixed k) or "learned" (FillLearner on the last public delivery days).
    anchored_shade: float | str = "learned"
    anchored_grid: tuple = DEFAULT_SHADE_GRID
    anchored_lookback_days: int = 60
    anchored_min_days: int = 10
    # v0.17.0: policy="spread_blocks" submits the locked P50 schedule as one SDAC linked block family
    # (parent BUY on the charge hours, child SELL on the discharge hours, fill-or-kill). The whole cycle
    # executes iff its market cash at the realised DA prices covers margin_mult x (fee + slip + wear) x
    # throughput and the discharge VWAP >= spread_sell_floor. Days with one side empty keep the lock.
    spread_margin_mult: float = 1.0
    spread_sell_floor: float = 0.0
    # v0.18.0: policy="exclusive_links" submits several candidate cycles per delivery day as one EPEX
    # Exclusive Links family (exclusive BUY parents, single-period SELL children); the exchange accepts at
    # most one parent, the valid one with the largest surplus. Uses spread_margin_mult / spread_sell_floor.
    xlinks_candidates: tuple = DEFAULT_CANDIDATES
    # v0.19.0: own-volume price impact (EUR/MWh per MW of the simulated unit's net DA position). 0 = price
    # taker (all published results). k = slope x fleet MW models a fleet of identical units bidding as one
    # portfolio: every settled tick pays p + k q (q = net bought MW), and policy="exclusive_links" clears each
    # alternative at its own impacted prices (EUPHEMIA evaluates blocks against the curve that contains them).
    price_impact_eur_mwh_per_mw: float = 0.0
    # v0.20.0: plan the lock (and every Exclusive Links candidate) with the same k in the cost-aware LP, i.e.
    # maximise sum p q - k q^2 instead of the price-taker sum p q. False = price-taker planning (v0.19.0).
    impact_aware_planning: bool = False
    # v0.21.0: optional per-hour k (EUR/MWh per MW), e.g. slope by residual-load bucket x fleet MW. When
    # given it replaces the scalar k everywhere (settlement, xlinks clearing, impact-aware planning).
    price_impact_series: object = None
    # v0.23.0: causal candidate pruning. 0 = submit every candidate (v0.22.0). M >= 1 = submit only the lock
    # plus the M - 1 candidates with the highest trailing-mean counterfactual clearing value over the last
    # xlinks_prune_window days (values come from a shadow clearing of the full pool after DA publication).
    xlinks_prune_top_m: int = 0
    xlinks_prune_window: int = 28
    xlinks_prune_min_days: int = 7
    xlinks_prune_dup_value: str = "inherit"  # inherit (pre-declared) | zero (post-hoc: duplicates score 0)
    # v0.25.0: dropped-child-aware candidates. False = submit each candidate plan as optimised (v0.18.0+).
    # True = a candidate whose plan discharges in hours where its own ex-ante price path is below the sell
    # floor (those single-period sell children are expected to be rejected) is re-optimised on the same path
    # with discharge forbidden in those hours, and the re-optimised plan is submitted instead.
    xlinks_dropped_child_aware: bool = False
    # v0.27.0: scenario check for sell children dropped despite a forecast above the floor. None = off.
    # A float in (0, 1] is the probability threshold: a candidate discharge hour is treated as expected to be
    # dropped when the share of fan-residual scenarios (last xlinks_scenario_drop_days public delivery days)
    # with price below the sell floor is >= threshold, in addition to the v0.25.0 path-below-floor rule.
    xlinks_scenario_drop_threshold: float | None = None
    xlinks_scenario_drop_days: int = 60
    xlinks_scenario_drop_min_days: int = 10
    # Warranty EFC budget (v0.10.0). "none" keeps the original behaviour.
    efc_budget: str = "none"  # none | flat | bank | shadow
    efc_lambda_max: float = 5.0  # shadow mode: max extra wear addend, €/MWh (v0.9.0 out-of-sample pick)
    efc_bank_ref: float = 30.0  # shadow mode: bank (units) at which the extra addend is zero (ASSUMED)
    warranty_units_per_year: float = 365.0  # ASSUMED warranty budget
    warranty_daily_max: float = 2.0  # ASSUMED daily limit (units/day)
    warranty_basis: str = "efc"  # efc | nameplate_discharge
    warranty_reset: str = "none"  # none | annual
    # Forecast and planning fidelity (v0.10.0). Defaults keep the original demo behaviour.
    forecast: str = "climatology"  # climatology (expanding, P10/P90 from one residual band) | rolling90 | ml (v0.12.0)
    # Information set at gate closure (v0.12.0): "strict" = delivery hours before the gate tick (pre-0.12
    # behaviour); "published" = the whole of D-1 (its DA prices were public since ~12:45 on D-2).
    info_set: str = "strict"
    fundamentals: dict | None = field(default=None, repr=False)  # day x hour TSO day-ahead panels for forecast="ml"
    # v0.14.0: replay stored daily fans ({"YYYY-MM-DD": DataFrame[p10, p50, p90] indexed by delivery hour});
    # used with forecast="precomputed" so fan-calibration experiments do not refit the ML model per arm.
    precomputed_fans: dict | None = field(default=None, repr=False)
    # v0.14.0: causal online calibration of the P10/P90 tails at gate closure (P50 untouched).
    fan_calibration: str = "none"  # none | quantile_tracking
    fan_calibration_lr: float = 48.0  # EUR/MWh per scored delivery day (tool choice, pre-declared)
    # v0.30.0: causal rolling correction of the whole forecast fan before planning (opt-in).
    forecast_correction: str = "none"  # none | hourly | shape | level
    forecast_correction_days: int = 60
    forecast_correction_min_days: int = 10
    forecast_correction_weight: float = 1.0
    # Optional earlier days: {"YYYY-MM-DD": DataFrame[p50, actual]} with the original forecast and realised price.
    forecast_correction_history: dict | None = field(default=None, repr=False)
    project_soc: bool = True  # plan D+1 from the SoC the locked D plan reaches at midnight (False = SoC at gate closure, pre-0.10 behaviour)

    def __post_init__(self) -> None:
        if self.battery is None:
            self.battery = BatteryConfig(degradation_eur_per_mwh=0.0)  # wear lives in ExecutionCosts
        if self.risk is None:
            self.risk = RiskLimits(
                max_cycles_per_day=DEFAULT_CYCLES_PER_DAY,
                max_drawdown_eur=DEFAULT_DRAWDOWN_EUR,
                enable_kill_switch=True,
            )
        if self.policy not in POLICIES:
            raise ValueError(f"Unknown simulator policy {self.policy!r}. Known: {', '.join(POLICIES)}")
        if isinstance(self.anchored_shade, str):
            if self.anchored_shade != "learned":
                raise ValueError("anchored_shade must be a number >= 0 or 'learned'")
        elif not (float(self.anchored_shade) >= 0):
            raise ValueError("anchored_shade must be >= 0")
        if self.spread_margin_mult < 0:
            raise ValueError("spread_margin_mult must be >= 0")
        if not (float(self.price_impact_eur_mwh_per_mw) >= 0):
            raise ValueError("price_impact_eur_mwh_per_mw must be >= 0")
        if isinstance(self.xlinks_candidates, str):
            self.xlinks_candidates = resolve_candidates(self.xlinks_candidates)  # v0.22.0 presets
        if not self.xlinks_candidates or "lock" not in self.xlinks_candidates:
            raise ValueError("xlinks_candidates must include 'lock'")
        candidate_price_paths(pd.DataFrame({"p10": [0.0], "p50": [0.0], "p90": [0.0]}), self.xlinks_candidates)
        if int(self.xlinks_prune_top_m) < 0 or int(self.xlinks_prune_window) < 1 or int(self.xlinks_prune_min_days) < 0:
            raise ValueError("xlinks_prune_top_m >= 0, xlinks_prune_window >= 1, xlinks_prune_min_days >= 0 required")
        if self.xlinks_scenario_drop_threshold is not None and not (0.0 < float(self.xlinks_scenario_drop_threshold) <= 1.0):
            raise ValueError("xlinks_scenario_drop_threshold must be None or in (0, 1]")
        if int(self.xlinks_scenario_drop_days) < 1 or int(self.xlinks_scenario_drop_min_days) < 1:
            raise ValueError("xlinks_scenario_drop_days and xlinks_scenario_drop_min_days must be >= 1")
        if self.xlinks_prune_dup_value not in ("inherit", "zero"):
            raise ValueError("xlinks_prune_dup_value must be 'inherit' or 'zero'")
        if self.cvar_scenarios not in ("history", "fan_residual"):
            raise ValueError("cvar_scenarios must be 'history' or 'fan_residual'")
        if self.forecast not in FORECASTS:
            raise ValueError(f"forecast must be one of {FORECASTS}")
        if self.forecast == "precomputed" and not self.precomputed_fans:
            raise ValueError("forecast='precomputed' needs precomputed_fans")
        ForecastCorrector.validate(self.forecast_correction, self.forecast_correction_days,
                                   self.forecast_correction_min_days, self.forecast_correction_weight)
        if self.forecast_correction_history:
            for d0, h0 in self.forecast_correction_history.items():
                if not isinstance(h0, pd.DataFrame) or not {"p50", "actual"}.issubset(h0.columns):
                    raise ValueError("forecast_correction_history days need a DataFrame with p50 and actual columns")
                if not isinstance(h0.index, pd.DatetimeIndex) or h0.index.tz is None:
                    raise ValueError("forecast_correction_history needs timezone-aware hourly indexes")
        if self.fan_calibration not in CALIBRATIONS:
            raise ValueError(f"fan_calibration must be one of {CALIBRATIONS}")
        if self.info_set not in INFO_SETS:
            raise ValueError(f"info_set must be one of {INFO_SETS}")
        if self.forecast == "ml" and self.info_set != "published":
            # The ML features need the complete D-1 price day; under "strict" that row is half empty.
            raise ValueError("forecast='ml' needs info_set='published' (the complete D-1 day is public at gate closure)")
        if self.efc_budget not in EFC_BUDGETS:
            raise ValueError(f"efc_budget must be one of {EFC_BUDGETS}")
        if self.warranty_basis not in WARRANTY_BASES or self.warranty_reset not in WARRANTY_RESETS:
            raise ValueError(f"warranty_basis in {WARRANTY_BASES}, warranty_reset in {WARRANTY_RESETS}")
        if self.efc_budget != "none" and self.policy != "cost_aware":
            # The other policies change volumes after the LP (bid clearing, ID re-opt) or use a
            # different LP, so a day cap would not be enforced; refuse rather than mislead.
            raise ValueError("efc_budget is only wired for policy='cost_aware'")

    def make_budget(self) -> EfcBudget | None:
        if self.efc_budget == "none":
            return None
        return EfcBudget(annual_efc=self.warranty_units_per_year, mode=self.efc_budget,
                         daily_max_efc=self.warranty_daily_max, lambda_max=self.efc_lambda_max,
                         bank_ref_efc=self.efc_bank_ref, basis=self.warranty_basis, reset=self.warranty_reset)

    def tick_units(self, grid_in_mwh: float, grid_out_mwh: float, energy_mwh: float) -> float:
        """Warranty units of one settled tick (nameplate = configured energy_mwh in the simulator)."""
        if self.warranty_basis == "efc":
            return (grid_in_mwh + grid_out_mwh) / (2.0 * energy_mwh)
        return grid_out_mwh / energy_mwh


@dataclass
class Simulator:
    scenario: Scenario
    config: SimConfig = field(default_factory=SimConfig)

    def run(self) -> dict[str, Any]:
        cfg = self.config
        prices = self.scenario.prices.copy()
        prices.index = pd.DatetimeIndex([as_berlin(t) for t in prices.index])
        batt = cfg.battery or BatteryConfig()
        state = BatteryState.from_config(batt)
        # Threshold / ML / PF start from the same SoC independently
        state_ml = BatteryState.from_config(batt)
        state_th = BatteryState.from_config(batt)
        state_pf = BatteryState.from_config(batt)
        risk = RiskManager(cfg.risk or RiskLimits())
        clock = SimClock(prices.index, speed=cfg.speed)

        plan_ml: dict[pd.Timestamp, Decision] = {}
        plan_th: dict[pd.Timestamp, Decision] = {}
        plan_da: dict[pd.Timestamp, Decision] = {}
        bid_curves: dict[pd.Timestamp, object] = {}
        pending_delivery_hours: pd.DatetimeIndex | None = None
        rows: list[dict[str, Any]] = []
        events: list[dict[str, Any]] = []
        forecasts: dict[str, pd.DataFrame] = {}
        raw_fans: dict[str, pd.DataFrame] = {}
        scored_days: set[str] = set()
        calibrator = make_calibrator(cfg.fan_calibration, cfg.fan_calibration_lr)
        policy = cfg.policy
        corrector = (ForecastCorrector(cfg.forecast_correction, cfg.forecast_correction_days,
                                       cfg.forecast_correction_min_days, cfg.forecast_correction_weight)
                     if cfg.forecast_correction != "none" else None)
        correction_seed = pd.Series(dtype=float)
        if corrector is not None and cfg.forecast_correction_history:
            seed_prices = []
            for d0 in sorted(cfg.forecast_correction_history):
                h0 = cfg.forecast_correction_history[d0]
                corrector.record(str(d0), h0["p50"])
                seed_prices.append(h0["actual"])
            correction_seed = pd.concat(seed_prices)
            correction_seed.index = pd.DatetimeIndex(correction_seed.index).tz_convert("UTC")

        # Oracle PF is computed once for the labelled baseline only; it is never
        # fed back into the agent's visible history or its schedule.
        pf_plan = _perfect_foresight(prices, batt, BatteryState.from_config(batt), cfg.costs)

        # Warranty budget bookkeeping (causal): realised units per delivery day, plus the
        # locked-but-not-yet-delivered rest of the current day at each gate closure.
        units_by_day: dict[str, float] = {}
        scheduled_days: list[str] = []
        budget_log: list[dict[str, Any]] = []
        cvar_log: list[dict[str, Any]] = []
        learner = (FillLearner(batt, cfg.costs, grid=tuple(cfg.anchored_grid), lookback_days=cfg.anchored_lookback_days,
                               min_days=cfg.anchored_min_days) if policy == "anchored_bids" else None)
        anchored_log: list[dict[str, Any]] = []
        spread_log: list[dict[str, Any]] = []
        pending_family = None
        pending_shadow = None
        dca_by_day: dict = {}
        sdp_by_day: dict = {}
        sdp_scenarios_by_day: dict = {}
        pruner = (CausalCandidatePruner(cfg.xlinks_candidates, cfg.xlinks_prune_top_m, cfg.xlinks_prune_window,
                                        cfg.xlinks_prune_min_days)
                  if policy == "exclusive_links" and cfg.xlinks_prune_top_m > 0 else None)

        hist_ml = pd.Series(dtype=float)
        ml_fc = MLGateForecaster(fundamentals=cfg.fundamentals) if cfg.forecast == "ml" else None
        warm = _to_berlin_series(self.scenario.history) if self.scenario.history is not None else None
        while not clock.done:
            ts = clock.step()
            if ts is None:
                break
            ts = as_berlin(ts)
            raw_px = prices.loc[ts] if ts in prices.index else np.nan
            visible = prices.loc[prices.index < ts]  # strictly before now: no lookahead
            # Threshold uses only visible history + current published? At a delivery
            # hour the DA price was published the previous afternoon; still, the
            # *schedule* for this day was locked at gate close. Threshold baseline
            # here also follows a day-locked plan from gate closure (fair compare).

            if is_gate_closure_tick(ts):
                # Calendar arithmetic (v0.12.0): before, delivery_day + 24 h started the delivery day at 01:00
                # after the spring DST change and at 23:00 of D-1 on the autumn change (one hour misaligned, one
                # hour never planned), and a fixed 24-hour range ignored 23- and 25-hour days.
                delivery = delivery_start_for_gate(ts)
                next_mid = pd.Timestamp(delivery.date() + pd.Timedelta(days=1)).tz_localize("Europe/Berlin")
                hours = prices.index[(prices.index >= delivery) & (prices.index < next_mid)]
                bias = cfg.forecast_bias
                if self.scenario.name == "forecast_failure" and bias == 0.0:
                    bias = 80.0
                seen = published_history(prices, ts, cfg.info_set)  # never includes delivery day D
                hist_fc = seen if warm is None else pd.concat([warm, seen])
                if cfg.forecast == "ml":
                    fan = ml_fc.fan(hist_fc, hours) + bias
                elif cfg.forecast == "rolling90":
                    q = rolling_hod_quantiles(hist_fc, hours, lookback_days=90)
                    fan = pd.DataFrame({"p10": q[0.1] + bias, "p50": q[0.5] + bias, "p90": q[0.9] + bias})
                elif cfg.forecast == "precomputed":
                    pre = cfg.precomputed_fans.get(str(delivery.date()))
                    if pre is None:
                        fan = _hour_climatology(seen, hours, bias=bias)
                    else:
                        fan = pre[["p10", "p50", "p90"]].reindex(hours) + bias
                else:
                    fan = _hour_climatology(seen, hours, bias=bias)
                if calibrator is not None:
                    # Score every earlier raw fan whose delivery day is fully public now (causal).
                    for d0 in sorted(raw_fans):
                        if d0 in scored_days:
                            continue
                        f0 = raw_fans[d0]
                        if len(f0) and len(seen) and f0.index.max() <= seen.index.max():
                            calibrator.update(f0, seen, day=d0)
                            scored_days.add(d0)
                    raw_fans[str(delivery.date())] = fan
                    fan = calibrator.apply(fan)
                if corrector is not None and len(hours):
                    dkey0 = str(delivery.date())
                    lower0 = (pd.Timestamp(dkey0) - pd.Timedelta(days=cfg.forecast_correction_days + 1)).tz_localize(
                        "Europe/Berlin").tz_convert("UTC")
                    parts0 = []
                    for p in (correction_seed, warm, seen):
                        if p is not None and len(p):
                            pi = pd.DatetimeIndex(p.index).tz_convert("UTC")
                            m0 = (pi >= lower0) & (pi < pd.Timestamp(dkey0).tz_localize("Europe/Berlin").tz_convert("UTC"))
                            parts0.append(pd.Series(p.to_numpy()[m0], index=pi[m0], dtype=float))
                    cutoff0 = delivery if cfg.info_set == "published" else ts
                    if parts0:
                        vis0 = pd.concat(parts0)
                        vis0.index = pd.DatetimeIndex(vis0.index).tz_convert("UTC")
                        vis0 = vis0[~vis0.index.duplicated(keep="last")]
                        vis0 = vis0[(vis0.index < pd.Timestamp(cutoff0).tz_convert("UTC"))
                                    & (vis0.index >= (pd.Timestamp(dkey0) - pd.Timedelta(days=cfg.forecast_correction_days + 1))
                                       .tz_localize("Europe/Berlin").tz_convert("UTC"))]
                    else:
                        vis0 = pd.Series(dtype=float)
                    raw0 = fan["p50"].copy()
                    fan = corrector.correct(dkey0, fan, vis0)
                    corrector.record(dkey0, raw0)
                forecasts[str(delivery.date())] = fan
                if len(hours):
                    start_ml = BatteryState(soc=state_ml.soc)
                    if cfg.project_soc:
                        start_ml = _project_soc(plan_ml, ts, batt, state_ml)
                    start_th = BatteryState(soc=state_th.soc)
                    lp_costs, caps = cfg.costs, {}
                    if cfg.efc_budget != "none":
                        budget = cfg.make_budget()
                        today = str(delivery_day(ts).date())
                        planned_rest = sum(
                            cfg.tick_units(dec.charge_mw, dec.discharge_mw, batt.energy_mwh)
                            for t, dec in plan_ml.items() if t >= ts and str(delivery_day(t).date()) == today
                        )
                        for d in scheduled_days:  # replay the budget in delivery order
                            budget.record(units_by_day.get(d, 0.0) + (planned_rest if d == today else 0.0))
                        caps = lp_caps(budget, batt.energy_mwh, batt.energy_mwh)
                        extra = budget.extra_wear_eur_per_mwh()
                        lp_costs = replace(cfg.costs, degradation_eur_per_mwh=cfg.costs.degradation_eur_per_mwh + extra)
                        budget_log.append({"delivery_day": str(delivery.date()), "allowance_units": budget.allowance_efc(),
                                           "extra_wear_eur_per_mwh": extra, "bank_units": budget.bank_before_today(),
                                           "used_units_to_date": budget.used_efc})
                        scheduled_days.append(str(delivery.date()))
                    imp = ({"impact_eur_mwh_per_mw": float(cfg.price_impact_eur_mwh_per_mw)}
                           if cfg.impact_aware_planning else {})
                    if cfg.impact_aware_planning and cfg.price_impact_series is not None:
                        imp = {"impact_eur_mwh_per_mw": _k_hours(cfg, fan["p50"].index)}
                    plan_da = solve_day_lp_with_costs(
                        fan["p50"], batt, start_ml, lp_costs, dt_h=1.0, note="sim_cost_aware", **caps, **imp
                    )
                    # Keep the locked rest of today (hours >= now); before v0.10.0 the whole plan was
                    # replaced at 12:00, so the afternoon and evening of every delivery day were never traded.
                    keep_ml = {k: v for k, v in plan_ml.items() if k >= ts}
                    plan_ml = {**keep_ml, **plan_da}
                    bid_curves = {k: v for k, v in bid_curves.items() if k >= ts}
                    pending_delivery_hours = hours
                    if policy == "quantile_bids":
                        bid_curves.update(build_curves_for_day(
                            fan["p10"], fan["p50"], fan["p90"], batt.power_mw, cfg.costs
                        ))
                    elif policy == "water_value_bids":
                        wv = water_value_on_path(fan["p50"], batt, start_ml.soc, cfg.costs, dt_h=1.0)
                        bid_curves.update(build_water_value_curves_for_day(
                            fan["p10"], fan["p50"], fan["p90"], wv, batt, cfg.costs
                        ))
                    elif policy == "anchored_bids":
                        dkey = str(delivery.date())
                        fan_d = fan.reindex(hours)
                        if cfg.anchored_shade == "learned":
                            k = learner.choose(dkey, seen)
                        else:
                            k = float(cfg.anchored_shade)
                        learner.record_plan(dkey, fan_d, plan_da)
                        bid_curves.update(build_shaded_anchored_curves(fan_d, plan_da, k, batt.power_mw))
                        anchored_log.append({"delivery_day": dkey, "k": None if np.isinf(k) else float(k)})
                    elif policy == "spread_blocks":
                        dkey = str(delivery.date())
                        pending_family = build_spread_family(
                            plan_da, hours, cfg.costs, margin_mult=cfg.spread_margin_mult,
                            sell_floor=cfg.spread_sell_floor, delivery_day=dkey)
                        if pending_family is None:
                            spread_log.append({"delivery_day": dkey, "outcome": "lock_fallback_one_sided"})
                    elif policy == "exclusive_links":
                        dkey = str(delivery.date())
                        fan_d = fan.reindex(hours)
                        cand_plans = {}
                        for cname, path in candidate_price_paths(fan_d, cfg.xlinks_candidates).items():
                            if cname == "lock":
                                cand_plans[cname] = plan_da
                                continue
                            extra = ({"max_throughput_mwh": 2.0 * THROUGHPUT_CAP_EFC[cname] * batt.energy_mwh}
                                     if cname in THROUGHPUT_CAP_EFC else caps)
                            cand_plans[cname] = solve_day_lp_with_costs(
                                path, batt, start_ml, lp_costs, dt_h=1.0, note=f"sim_xlinks_{cname}", **extra, **imp)
                        if cfg.xlinks_dropped_child_aware:
                            cand_plans, dca_by_day[dkey] = _dropped_child_aware_plans(
                                cand_plans, fan_d, hours, batt, start_ml, lp_costs, caps, imp, cfg)
                        if cfg.xlinks_scenario_drop_threshold is not None:
                            past_s = {d: f for d, f in forecasts.items() if d != dkey}
                            scen_s = fan_residual_scenarios(fan_d["p50"], past_s, seen,
                                                            n_days=int(cfg.xlinks_scenario_drop_days),
                                                            min_days=int(cfg.xlinks_scenario_drop_min_days))
                            sdp_scenarios_by_day[dkey] = len(scen_s)
                            cand_plans, sdp_by_day[dkey] = _scenario_drop_plans(
                                cand_plans, fan_d, hours, batt, start_ml, lp_costs, caps, imp, cfg, scen_s)
                        if pruner is not None:
                            # Shadow family of the whole pool: valued after DA publication only (causal scoring).
                            pending_shadow = build_exclusive_links(
                                cand_plans, hours, cfg.costs, margin_mult=cfg.spread_margin_mult,
                                sell_floor=cfg.spread_sell_floor, delivery_day=dkey)
                            sel = pruner.select(dkey)
                            cand_plans = {n: cand_plans[n] for n in sel if n in cand_plans}
                        pending_family = build_exclusive_links(
                            cand_plans, hours, cfg.costs, margin_mult=cfg.spread_margin_mult,
                            sell_floor=cfg.spread_sell_floor, delivery_day=dkey)
                        if pending_family is None:
                            spread_log.append({"delivery_day": dkey, "outcome": "lock_fallback_one_sided"})
                    elif policy == "cvar":
                        scen_paths = []
                        if cfg.cvar_scenarios == "fan_residual":
                            past = {d: f for d, f in forecasts.items() if d != str(delivery.date())}
                            scen_paths = fan_residual_scenarios(fan["p50"].reindex(hours), past, seen, n_days=60)
                            cvar_log.append({"delivery_day": str(delivery.date()), "n_scenarios": len(scen_paths),
                                             "source": "fan_residual" if scen_paths else "history_fallback"})
                        if not scen_paths:
                            scen_paths = historical_day_scenarios(visible, hours, n_days=60)
                        if scen_paths:
                            plan_ml = {**keep_ml, **solve_day_lp_cvar(
                                scen_paths, batt, start_ml, cfg.costs, lam=cfg.cvar_lambda, note="sim_cvar"
                            )}
                    plan_th = {**{k: v for k, v in plan_th.items() if k >= ts}, **_threshold_day(fan["p50"], batt, start_th)}
                    events.append({
                        "ts": str(ts),
                        "type": "gate_closure",
                        "delivery_day": str(delivery.date()),
                        "policy": policy,
                        "visible_hours": int(len(visible)),
                        "forecast_p50_mean": float(fan["p50"].mean()) if len(fan) else None,
                    })

            if policy == "id_reopt" and is_da_publication_tick(ts) and pending_delivery_hours is not None:
                hours = pending_delivery_hours
                day_px = prices.reindex(hours).dropna()
                if len(day_px) and plan_da:
                    # Realised DA for tomorrow is public at this tick; not lookahead.
                    soc_id = _project_soc(plan_ml, ts, batt, state_ml).soc if cfg.project_soc else state_ml.soc
                    out = reoptimize_after_da(
                        plan_da, day_px, batt, soc_id, IntradayLayerConfig(da_costs=cfg.costs)
                    )
                    phys = out["physical_actions"]
                    new_hours = set(hours)
                    plan_ml = {k: v for k, v in plan_ml.items() if k not in new_hours}
                    for _, row in phys.iterrows():
                        plan_ml[pd.Timestamp(row["ts"])] = Decision(
                            charge_mw=float(row["charge_mw"]),
                            discharge_mw=float(row["discharge_mw"]),
                            note="sim_id_reopt",
                        )
                    events.append({
                        "ts": str(ts),
                        "type": "id_reopt",
                        "id_price_source": out["id_price_source"],
                        "id_throughput_mwh": out["id_throughput_mwh"],
                    })

            if pruner is not None and is_da_publication_tick(ts) and pending_shadow is not None:
                sh, pending_shadow = pending_shadow, None
                sh_px = prices.reindex(sh.hours)
                if not sh_px.isna().any():
                    k_sh = (cfg.price_impact_eur_mwh_per_mw if cfg.price_impact_series is None else _k_series(cfg))
                    sres = clear_exclusive_links(sh, sh_px, impact_eur_mwh_per_mw=k_sh)
                    pruner.record(sh.delivery_day, values_with_duplicates(
                        {k: v["value"] for k, v in sres["per_alt"].items()}, sh.meta["duplicates"], pruner.pool,
                        dup_value=cfg.xlinks_prune_dup_value))

            if policy == "exclusive_links" and is_da_publication_tick(ts) and pending_family is not None:
                fam, pending_family = pending_family, None
                day_px = prices.reindex(fam.hours)
                entry = {"delivery_day": fam.delivery_day, "n_alternatives": len(fam.alternatives),
                         "alternatives": [a.name for a in fam.alternatives], "duplicates": fam.meta["duplicates"],
                         "n_children": fam.meta["n_children"]}
                if day_px.isna().any():
                    entry["outcome"] = "lock_fallback_price_gap"
                else:
                    # Same publication-tick logic as spread_blocks: the exchange uses these prices.
                    k_xl = (cfg.price_impact_eur_mwh_per_mw if cfg.price_impact_series is None
                            else _k_series(cfg))
                    res = clear_exclusive_links(fam, day_px, impact_eur_mwh_per_mw=k_xl)
                    plan_ml.update(apply_exclusive_outcome(fam, res))
                    entry.update({"outcome": "accepted" if res["chosen"] else "none", "chosen": res["chosen"],
                                  "accepted_surplus": round(res["accepted_surplus"], 3),
                                  "n_dropped_children": res["n_dropped_children"],
                                  "accepted_mwh": round(sum(abs(_net_decision(d.charge_mw, d.discharge_mw)[0])
                                                            + abs(_net_decision(d.charge_mw, d.discharge_mw)[1])
                                                            for d in apply_exclusive_outcome(fam, res).values()), 4),
                                  "values": {k: round(v["value"], 3) for k, v in res["per_alt"].items()}})
                if cfg.xlinks_dropped_child_aware:
                    entry["dropped_child_aware"] = dca_by_day.get(fam.delivery_day, [])
                if cfg.xlinks_scenario_drop_threshold is not None:
                    entry["scenario_drop"] = sdp_by_day.get(fam.delivery_day, [])
                    entry["scenario_drop_n_scenarios"] = sdp_scenarios_by_day.get(fam.delivery_day, 0)
                spread_log.append(entry)
                events.append({"ts": str(ts), "type": "exclusive_links_clearing", "delivery_day": fam.delivery_day,
                               "outcome": entry["outcome"]})

            if policy == "spread_blocks" and is_da_publication_tick(ts) and pending_family is not None:
                fam, pending_family = pending_family, None
                fam_hours = sorted(set(fam.parent.volumes) | set(fam.child.volumes))
                day_px = prices.reindex(fam_hours)
                entry = {"delivery_day": fam.delivery_day, "margin_eur": round(fam.margin_eur, 3),
                         "charge_limit": round(fam.parent.limit, 3), "sell_floor": fam.child.limit,
                         "v_charge_mwh": round(fam.parent.volume_mwh, 4), "v_discharge_mwh": round(fam.child.volume_mwh, 4),
                         "limits_clipped": fam.limits_clipped}
                if day_px.isna().any():
                    entry["outcome"] = "lock_fallback_price_gap"  # outage: hourly price-taking lock stays
                else:
                    # DA results for D are public at this tick (about 12:57 D-1); the exchange clears the
                    # blocks with the same prices, so applying the outcome now is not lookahead.
                    res = clear_linked_pair(fam.parent, fam.child, day_px)
                    plan_ml.update(apply_outcome(fam, res["outcome"]))
                    entry.update({k: (round(v, 3) if isinstance(v, float) else v) for k, v in res.items()})
                spread_log.append(entry)
                events.append({"ts": str(ts), "type": "spread_block_clearing", "delivery_day": fam.delivery_day,
                               "outcome": entry["outcome"]})

            # Settlement at delivery ticks uses the realised (possibly NaN) price.
            def _act(plan, st, *, count_cycles=True):
                dec = plan.get(ts) or Decision()
                ch, dh = _net_decision(dec.charge_mw, dec.discharge_mw)
                if not np.isfinite(raw_px):
                    events.append({"ts": str(ts), "type": "data_outage", "action": "hold"})
                    ch, dh = 0.0, 0.0
                if risk.killed:
                    ch, dh = 0.0, 0.0
                ch, dh, _reasons = risk.clip_dispatch(
                    charge_mw=ch,
                    discharge_mw=dh,
                    power_mw=batt.power_mw,
                    soc=st.soc,
                    soc_min=batt.soc_min,
                    soc_max=batt.soc_max,
                    energy_mwh=batt.energy_mwh,
                    eta_charge=batt.eta_charge,
                    eta_discharge=batt.eta_discharge,
                    dt_h=1.0,
                    cycle_increment_if_full=0.0,
                )
                new_st, gin, gout = apply_dispatch(batt, st, charge_mw=ch, discharge_mw=dh, dt_h=1.0)
                if count_cycles:
                    risk.day_cycles += (gin + gout) / (2.0 * batt.energy_mwh) if batt.energy_mwh else 0.0
                return new_st, gin, gout, ch, dh

            risk.reset_day(str(delivery_day(ts).date()))
            if learner is not None:
                learner.record_start_soc(str(ts.date()), state_ml.soc)  # realised SoC at the day's first tick
            if policy in ("quantile_bids", "water_value_bids", "anchored_bids") and ts in bid_curves and np.isfinite(raw_px):
                ch_b, dh_b = bid_curves[ts].accepted_volume(float(raw_px))
                plan_ml[ts] = Decision(charge_mw=ch_b, discharge_mw=dh_b, note="sim_bid_clear")
            state_ml, gin_m, gout_m, ch_m, dh_m = _act(plan_ml, state_ml, count_cycles=True)
            if cfg.efc_budget != "none" and (gin_m or gout_m):
                dkey = str(delivery_day(ts).date())
                units_by_day[dkey] = units_by_day.get(dkey, 0.0) + cfg.tick_units(gin_m, gout_m, batt.energy_mwh)
            state_th, gin_t, gout_t, ch_t, dh_t = _act(plan_th, state_th, count_cycles=False)
            if np.isfinite(raw_px):
                # Running net equity for the kill switch (fee+slip+deg on this tick).
                add = cfg.costs.fee_eur_per_mwh + cfg.costs.degradation_eur_per_mwh
                slip = cfg.costs.slippage_eur_per_mwh
                k_tick = (cfg.price_impact_eur_mwh_per_mw if cfg.price_impact_series is None
                          else _k_at(cfg, ts))
                px_eff = float(raw_px) + k_tick * (gin_m - gout_m)
                step = -gin_m * (px_eff + slip) + gout_m * (px_eff - slip) - (gin_m + gout_m) * add
                # stash on risk via a private running cash
                risk._cash = getattr(risk, "_cash", 0.0) + step
                risk.update_equity(float(risk._cash))
            dec_pf = pf_plan.get(ts) or Decision()
            if np.isfinite(raw_px) and not risk.killed:
                ch_p, dh_p = _net_decision(dec_pf.charge_mw, dec_pf.discharge_mw)
                state_pf, gin_p, gout_p = apply_dispatch(batt, state_pf, charge_mw=ch_p, discharge_mw=dh_p, dt_h=1.0)
            else:
                gin_p = gout_p = 0.0

            px = float(raw_px) if np.isfinite(raw_px) else None
            row = {
                "ts": ts,
                "price": px if px is not None else np.nan,
                "visible_hours": int(len(visible)),
                "grid_in_mwh": gin_m,
                "grid_out_mwh": gout_m,
                "charge_mw": ch_m,
                "discharge_mw": dh_m,
                "soc": state_ml.soc,
                "cycles": state_ml.cycles,
                "th_grid_in_mwh": gin_t,
                "th_grid_out_mwh": gout_t,
                "th_soc": state_th.soc,
                "pf_grid_in_mwh": gin_p,
                "pf_grid_out_mwh": gout_p,
                "pf_soc": state_pf.soc,
                "killed": bool(risk.killed),
                "kill_reason": risk.kill_reason,
            }
            # Running equity after this tick (gross mid; net from costs later in batch)
            rows.append(row)
            if risk.killed and (not events or events[-1].get("type") != "kill_switch"):
                events.append({"ts": str(ts), "type": "kill_switch", "reason": risk.kill_reason})

            snap = {"ts": str(ts), "price": px, "soc": state_ml.soc, "killed": risk.killed}
            if cfg.on_tick:
                cfg.on_tick(snap)

        actions = pd.DataFrame(rows)
        if len(actions):
            actions = actions.reset_index(drop=True)

        k_imp = float(cfg.price_impact_eur_mwh_per_mw)
        if len(actions):
            # v0.19.0: price each strategy actually pays/receives (= price when k_imp = 0).
            if cfg.price_impact_series is None:
                k_row = k_imp
            else:  # v0.21.0: per-hour k
                k_row = pd.Series([_k_at(cfg, t) for t in pd.to_datetime(actions["ts"], utc=True)],
                                  index=actions.index).to_numpy()
                actions["impact_k"] = k_row
            for pre, gi, go in (("", "grid_in_mwh", "grid_out_mwh"), ("th_", "th_grid_in_mwh", "th_grid_out_mwh"),
                                ("pf_", "pf_grid_in_mwh", "pf_grid_out_mwh")):
                actions[f"{pre}price_eff"] = actions["price"] + k_row * (actions[gi] - actions[go])

        def _pnl(gin_col, gout_col):
            pcol = {"grid_in_mwh": "price_eff", "th_grid_in_mwh": "th_price_eff", "pf_grid_in_mwh": "pf_price_eff"}[gin_col]
            acts = pd.DataFrame({
                "ts": actions["ts"],
                "price": actions[pcol].fillna(0.0),
                "grid_in_mwh": actions[gin_col],
                "grid_out_mwh": actions[gout_col],
            })
            # Zero-price on outage hours with zero volume is fine (volume is 0).
            net = apply_costs_to_actions(acts, cfg.costs)
            gross = apply_costs_to_actions(acts, ExecutionCosts(0.0, 0.0, 0.0, label="zero"))
            return net, gross

        ml_net, ml_gross = _pnl("grid_in_mwh", "grid_out_mwh")
        th_net, th_gross = _pnl("th_grid_in_mwh", "th_grid_out_mwh")
        pf_net, pf_gross = _pnl("pf_grid_in_mwh", "pf_grid_out_mwh")

        # Post-run check of the drawdown limit on the net (after fee + wear) equity path. v0.12.0 fix: this
        # used to replay the path into the same RiskManager whose peak already held the in-loop maximum, so
        # any run whose equity ever exceeded the limit was flagged "killed" at the first tick although no
        # trade had been blocked. A fresh manager is used now; `killed` reports the in-loop switch (the one
        # that blocks dispatch) and `net_drawdown_breached` the post-run check.
        post = RiskManager(cfg.risk or RiskLimits())
        for eq in ml_net["equity_eur"]:
            post.update_equity(float(eq))
            if post.killed:
                break

        def _final(res):
            return float(res["final_cash_eur"])

        summary = {
            "paper_trading_only": True,
            "no_real_orders": True,
            "scenario": self.scenario.to_meta(),
            "seed": cfg.seed,
            "speed": cfg.speed,
            "gate_closure": "12:00 Europe/Berlin on D-1; no lookahead into delivery-day prices",
            "policy": policy,
            "cvar_lambda": cfg.cvar_lambda if policy == "cvar" else None,
            "cvar_scenarios": cfg.cvar_scenarios if policy == "cvar" else None,
            "cvar_log": cvar_log,
            "anchored_shade": (cfg.anchored_shade if policy == "anchored_bids" else None),
            "anchored_log": anchored_log,
            "anchored_learner_log": learner.log if learner is not None else [],
            "spread_blocks": None if policy != "spread_blocks" else {
                "margin_mult": cfg.spread_margin_mult, "sell_floor": cfg.spread_sell_floor,
                "assumptions": "price taker; no paradoxically rejected blocks; hourly blocks vs hourly-mean DA; MAR = 1",
                "log": spread_log},
            "price_impact_eur_mwh_per_mw": k_imp,
            "impact_aware_planning": bool(cfg.impact_aware_planning),
            "exclusive_links": None if policy != "exclusive_links" else {
                "margin_mult": cfg.spread_margin_mult, "sell_floor": cfg.spread_sell_floor,
                "candidates": list(cfg.xlinks_candidates),
                "dropped_child_aware": bool(cfg.xlinks_dropped_child_aware),
                "scenario_drop": None if cfg.xlinks_scenario_drop_threshold is None else {
                    "threshold": float(cfg.xlinks_scenario_drop_threshold), "days": int(cfg.xlinks_scenario_drop_days),
                    "min_days": int(cfg.xlinks_scenario_drop_min_days)},
                "prune": None if pruner is None else {"top_m": pruner.top_m, "window_days": pruner.window_days,
                                                      "min_days": pruner.min_days, "dup_value": cfg.xlinks_prune_dup_value,
                                                      "log": pruner.log},
                "assumptions": "price taker; no paradoxically rejected blocks; hourly blocks vs hourly-mean DA; MAR = 1; no SAB fee",
                "log": spread_log},
            "forecast": cfg.forecast,
            "info_set": cfg.info_set,
            "project_soc": cfg.project_soc,
            "warranty_budget": None if cfg.efc_budget == "none" else {
                "mode": cfg.efc_budget, "basis": cfg.warranty_basis, "reset": cfg.warranty_reset,
                "units_per_year_assumed": cfg.warranty_units_per_year, "daily_max_assumed": cfg.warranty_daily_max,
                "lambda_max": cfg.efc_lambda_max if cfg.efc_budget == "shadow" else None,
                "base_wear_eur_per_mwh": cfg.costs.degradation_eur_per_mwh,
                "scheduled_days": len(scheduled_days),
                "units_used": float(sum(units_by_day.get(d, 0.0) for d in scheduled_days)),
                "units_by_day": {d: units_by_day.get(d, 0.0) for d in scheduled_days},
                "allocation": budget_log,
            },
            "costs": cfg.costs.to_dict(),
            "battery": asdict(batt),
            "risk": {
                "max_cycles_per_day": cfg.risk.max_cycles_per_day if cfg.risk else None,
                "max_drawdown_eur": cfg.risk.max_drawdown_eur if cfg.risk else None,
                "killed": bool(risk.killed),
                "kill_reason": risk.kill_reason,
                "net_drawdown_breached": bool(post.killed),
                "net_drawdown_reason": post.kill_reason,
            },
            "pnl": {
                "ml_gross_eur": _final(ml_gross),
                "ml_net_eur": _final(ml_net),
                "threshold_gross_eur": _final(th_gross),
                "threshold_net_eur": _final(th_net),
                "perfect_foresight_gross_eur": _final(pf_gross),
                "perfect_foresight_net_eur": _final(pf_net),
            },
            "capture_vs_pf_net_pct": (
                100.0 * _final(ml_net) / _final(pf_net) if _final(pf_net) else None
            ),
            "events": events,
            "forecasts": {k: v.to_dict(orient="list") | {"index": [str(i) for i in v.index]} for k, v in forecasts.items()},
            "forecast_correction": None if corrector is None else {
                "mode": cfg.forecast_correction, "days": int(cfg.forecast_correction_days),
                "min_days": int(cfg.forecast_correction_min_days), "weight": float(cfg.forecast_correction_weight),
                "log": corrector.log},
            "fan_calibration": None if calibrator is None else {
                "kind": cfg.fan_calibration, "lr": cfg.fan_calibration_lr, "n_updates": calibrator.n_updates,
                "final_m_lo": calibrator.m_lo, "final_m_hi": calibrator.m_hi, "path": calibrator.history},
            "raw_forecasts": {k: v.to_dict(orient="list") | {"index": [str(i) for i in v.index]} for k, v in raw_fans.items()},
            "n_ticks": int(len(actions)),
            "limitations": [
                "Paper trading only — no exchange connectivity, no real orders.",
                "Intraday/imbalance uses labelled proxies (ID mid = DA, reBAP = DA) when policy=id_reopt; Energy-Charts has no public ID series and official reBAP needs OAuth. Tick accounting still applies the DA fee preset.",
                "Sourced fee preset is ECC DA clearing only; current EPEX trading fee is not in the public price list; degradation is still ASSUMED.",
                "Perfect foresight is an oracle baseline with lookahead; the agent never sees it.",
                "These figures are not real-money performance.",
            ],
        }
        summary["actions"] = actions
        summary["equity"] = {
            "ml_net": ml_net["equity_eur"],
            "ml_gross": ml_gross["equity_eur"],
            "threshold_net": th_net["equity_eur"],
            "perfect_foresight_net": pf_net["equity_eur"],
        }
        return summary


def _threshold_day(prices: pd.Series, battery: BatteryConfig, state: BatteryState) -> dict[pd.Timestamp, Decision]:
    strat = ThresholdArbitrage()
    hist = pd.Series(dtype=float)
    out: dict[pd.Timestamp, Decision] = {}
    st = BatteryState(soc=state.soc)
    for ts, px in prices.items():
        hist = pd.concat([hist, pd.Series({ts: float(px)})])
        out[pd.Timestamp(ts)] = strat.decide(
            ts=pd.Timestamp(ts), price=float(px), history=hist, battery=battery, state=st, remaining_day_prices=None
        )
        # do not advance SoC here; settlement advances it later
    return out


def _perfect_foresight(
    prices: pd.Series, battery: BatteryConfig, state: BatteryState, costs: ExecutionCosts
) -> dict[pd.Timestamp, Decision]:
    """Oracle: day-by-day LP on realised prices. Labelled baseline only."""
    plan: dict[pd.Timestamp, Decision] = {}
    px = prices.dropna().copy()
    if px.empty:
        return plan
    st = BatteryState(soc=state.soc)
    px.index = pd.DatetimeIndex([as_berlin(t) for t in px.index])
    for _, day_px in px.groupby(px.index.date):
        part = solve_day_lp_with_costs(day_px, battery, st, costs, dt_h=1.0, note="oracle_pf")
        plan.update(part)
        # Advance oracle SoC on realised dispatch so the next day starts consistently
        for ts, dec in part.items():
            ch, dh = _net_decision(dec.charge_mw, dec.discharge_mw)
            st, _, _ = apply_dispatch(battery, st, charge_mw=ch, discharge_mw=dh, dt_h=1.0)
    return plan


def run_simulation(scenario: Scenario, config: SimConfig | None = None) -> dict[str, Any]:
    return Simulator(scenario, config or SimConfig()).run()

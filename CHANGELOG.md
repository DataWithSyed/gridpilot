# Changelog

All notable changes to [DataWithSyed/gridpilot](https://github.com/DataWithSyed/gridpilot). Dates follow the git author date (box-local, Asia/Karachi). Built from `git log`; this file does not invent results.

The package version in `pyproject.toml` is **0.30.0**. **Paper trading only** throughout.

## 0.30.0 — 2027-01-01

### Added

- Opt-in causal forecast correction in the main simulator: `SimConfig.forecast_correction` and `--forecast-correction hourly|shape|level`, with configurable lookback and weight and optional warm-start history. Default off.
- `packages/simulator/scripts/run_forecast_correction_sim.py` -> `FORECAST_CORRECTION_SIM.md`, json, daily csv and chart. 16 new tests.
- Docs: `docs/FORECAST_CORRECTION.md`, RESULTS 5aa, README.

### Results (paper only)

- Pre-declared primary (W1, lock): hourly correction − uncorrected **+1.60 EUR/day [95 % CI −0.18, +3.23]**.
- Pooled over 1,093 days: lock **+2.06 [+0.99, +3.20]**, Exclusive Links ext13 **+1.04 [+0.06, +2.23]**. Defaults unchanged.

## 0.29.0 — 2026-12-31

### Added

- `gridpilot_forecast.scenario_impact_lp.ablation_inputs` and `ABLATION_ARMS`: planning inputs for five risk-neutral arms (P50; P50 + level bias; P50 + hourly bias; recent impact slope; both).
- `packages/simulator/scripts/run_scenario_ablation_sim.py` -> `SCENARIO_ABLATION_SIM.md`, json, daily csv and chart. Reproduces the v0.28.0 P50 and risk-neutral daily values (max difference 5e-5 EUR). 4 new tests.
- Docs: RESULTS 5z, README.

### Results (paper only)

- Pre-declared primary (W2, 1,000 MW, fixed-impact settlement): P50 + hourly bias − P50 **+3.47 EUR/day [90 % CI +1.56, +6.09]**.
- Recent impact slope alone −0.20 [−0.49, +0.04]; on top of the bias correction +0.06 [−0.14, +0.23]; level-only bias +0.04 [−0.10, +0.17]. The v0.28.0 risk-neutral gain is the hourly shape correction: it widens the P50's mean daily spread from 104.2 to 127.7 EUR/MWh (actual 132.4) although the MAE rises from 23.02 to 24.33. Defaults unchanged.

## 0.28.0 — 2026-12-29

### Added

- `gridpilot_forecast.scenario_impact_lp`: joint price-and-impact scenario LP for a firm, daily-cyclic paper schedule, with optional CVaR weighting.
- `packages/simulator/scripts/run_scenario_impact_sim.py` -> `SCENARIO_IMPACT_SIM.md`, json, daily csv and chart. 16 new tests.
- Docs: RESULTS 5y, README.

### Results (paper only)

- Pre-declared primary (W2, 1,000 MW): joint CVaR − P50 fixed impact **−7.32 EUR/day [90 % CI −9.86, −4.27]**.
- Secondary: risk-neutral scenario LP +3.53 [+1.63, +6.13] EUR/day versus the same baseline. Simulator defaults unchanged.

## 0.27.0 — 2026-12-27

### Added

- Scenario check for Exclusive Links sell children dropped despite a forecast above the floor (opt-in, default off): `SimConfig.xlinks_scenario_drop_threshold` / `--xlinks-scenario-drop-threshold`. Starts from the v0.25.0 path-below-floor rule and also forbids discharge in candidate discharge hours where the share of fan-residual scenarios (last 60 public delivery days, v0.15.0) below the sell floor is >= threshold; the candidate is re-optimised on its own path. With no scenarios it reduces exactly to v0.25.0.
- `packages/forecast/src/gridpilot_forecast/xlinks_scenario_drop.py`: scenario probability below the floor, flagged discharge hours.
- `packages/simulator/scripts/run_xlinks_scenario_drop_sim.py` -> `XLINKS_SCENARIO_DROP_SIM.md`, json, daily csv. Three windows as v0.26.0 (1,093 days).
- 6 tests (`packages/simulator/tests/test_sim_scenario_drop.py`).
- Docs: RESULTS 5x, README. Also explains the 2024-10-17 W1 loss of ext13 against all6.

### Results (paper only)

- Pre-declared primary (W1, price taker, N = 0): **ext13+sdp50 - ext13+dca 0.000 EUR/day [95 % CI 0.000, 0.000]**. Same on W2, W3 and pooled; identical daily net on all 1,093 days (better 0, worse 0).
- sdp50 - ext13 equals dca - ext13: pooled +0.371 [+0.067, +0.829]. Threshold 0.3 - dca: W1 +0.003 [+0.000, +0.008], pooled +0.001 [+0.000, +0.003]. Threshold 0.7: no change. 1 GW: 0.000.
- The scenario check flagged candidates on 8 / 13 / 15 days (threshold 0.5) and replanned 36 / 14 / 48 candidates, with scenario-only flags on 2 / 0 / 2 days, but the executed value did not change.
- 2024-10-17: all6 and ext13 both selected p90 (accepted surplus 335.67, no dropped children). ext13 had selected two_cycle on 16 October and ended that day at SoC 0.050, while all6 ended at 0.426 holding energy bought at 20:00; all6 therefore bought less on 17 October. Over 16-17 October ext13 nets 530.27 vs 496.86 EUR for all6. The -11.88 EUR is a calendar-day boundary effect, not a worse choice on 17 October.
- Verdict: negative result. The scenario check adds nothing to dca. It stays opt-in and off by default.

## 0.26.0 — 2026-12-26

### Added

- Three-year stability check of the unchanged v0.25.0 Exclusive Links arms (lock, all6, all6+dca, ext13, ext13+dca), adding an earlier year W1 2023-11-01 -> 2024-10-30 that no earlier Exclusive Links result used, next to W2 2024-11-01 -> 2025-10-30 and W3 2025-11-01 -> 2026-10-30 (1,093 delivery days). No library behaviour or default changes.
- `packages/simulator/src/gridpilot_simulator/multiyear.py`: disjoint-window check, within-window stratified moving-block bootstrap CI, realised daily price-spread terciles (descriptive), regime breakdown, walk-forward arm selection.
- `packages/simulator/scripts/run_xlinks_multiyear_sim.py` -> `XLINKS_MULTIYEAR_SIM.md`, json, daily csv, png.
- 8 tests (`packages/simulator/tests/test_sim_multiyear.py`).
- Docs: RESULTS 5w, README.

### Results (paper only)

- Pre-declared primary (W1, price taker, N = 0): **ext13+dca - ext13 +0.230 EUR/day [95 % CI +0.000, +0.668]** (54,544.82 vs 54,460.90 EUR per 1 MW unit-year); better on 3 of 365 days, worse on 0.
- Pooled over three years: ext13+dca - ext13 **+0.371 [+0.067, +0.829]**; never worse on any of the 1,093 days. ext13 - all6 pooled **+1.450 [+1.145, +1.761]** (+1.42 / +1.05 / +1.89 per window). ext13+dca - lock pooled +11.821 [+10.276, +13.195].
- By realised spread tercile (pooled, descriptive): dca gain +0.038 [+0.000, +0.126] low, +0.279 [+0.014, +0.701] mid, +0.798 [+0.000, +1.942] high spread.
- Walk-forward arm choice picked ext13+dca for W2 and for W3 and it was the best arm in both test windows (regret 0).
- 1 GW impact-aware (linear slope PROXY): dca gain pooled +0.024 [+0.003, +0.051], near zero.
- Caveat: on W1 ext13 lost to all6 on 2024-10-17 (-11.88 EUR) and dca did not repair it.
- Verdict: dca never hurt as a price taker over three years and adds a small average gain that acts on about 1 % of days. It stays opt-in and off by default.

## 0.25.0 — 2026-12-25

### Added

- Dropped-child-aware Exclusive Links candidates, opt-in: `SimConfig.xlinks_dropped_child_aware` and `gridpilot-sim run --xlinks-dropped-child-aware` (default off, so every earlier result is unchanged). A candidate whose plan discharges in hours where its own ex-ante price path is below the sell floor (those single-period sell children are expected to be rejected) is re-optimised on the same path with discharge forbidden there, and the re-optimised plan is submitted instead.
- `solve_day_lp_with_costs(..., forbid_discharge_at=None)`: optional hours with discharge fixed to 0 (also in the impact-aware piecewise-linear solve).
- `expected_dropped_sell_hours` and `simulate_executed_schedule` in `gridpilot_forecast.exclusive_links` (diagnostics: the physical schedule when given sell children are dropped).
- `packages/simulator/scripts/run_xlinks_dropped_child_sim.py` -> `XLINKS_DROPPED_CHILD_SIM.md`, json, daily csv, png, on both the previous-year and the reference window.
- 8 tests (`packages/forecast/tests/test_dropped_child_aware.py`, `packages/simulator/tests/test_sim_dropped_child.py`).
- Docs: RESULTS 5v, SIMULATOR, README.

### Results (paper only)

- Pre-declared primary (previous-year window, price taker, N = 0): **ext13+aware - ext13 +0.365 EUR/day [95 % CI 0.000, +0.980]** (net 72,371.79 vs 72,238.84 EUR per 1 MW unit-year); better on 2 days, worse on 0. Check on the reference window: **+0.518 [+0.008, +1.440]** (78,940.61 vs 78,751.91); better on 5 days, worse on 0.
- 2025-05-10: ext13 362.41 -> ext13+aware 450.04 EUR, equal to all6 and the lock; the -87.63 EUR failure is removed. ext13+aware - all6+aware +1.279 [+0.947, +1.697] (previous year) and +1.921 [+1.468, +2.504] (reference).
- all6+aware - all6: +0.134 [0.000, +0.392] and +0.484 [0.000, +1.397]. 1 GW impact-aware: 0.000 (previous year, identical) and +0.050 [-0.005, +0.129] (reference, 2 days slightly worse).
- Verdict: removes the known failure and is never worse at N = 0 in either window, but the gain is small and the primary CI touches zero. Flag stays opt-in, default off.

## 0.24.0 — 2026-12-24

### Added

- `packages/simulator/scripts/run_xlinks_oos_sim.py`: replays the unchanged v0.22.0 Exclusive Links menus (lock, all6, ext13, shift, quantile, vol) on the previous year 2024-11-01 -> 2025-10-30 -> `XLINKS_OOS_SIM.md`, `xlinks_oos_sim.json`, daily csv, png. No library or default changes.
- 3 tests (`packages/simulator/tests/test_sim_xlinks_oos.py`).
- Docs: RESULTS 5u, SIMULATOR, README.

### Results (paper only)

- Pre-declared primary (price taker, N = 0): **ext13 - all6 +1.05 EUR/day [95 % CI +0.46, +1.57]** (net 72,239 vs 71,857 EUR per 1 MW unit-year; lock 67,930), smaller than +1.89 on the reference window but still above zero. ext13 - lock +11.84 [+9.26, +14.95]. At 1 GW impact-aware (slope PROXY 3.31 EUR/MWh per GW): ext13 - all6 +1.63 [+1.20, +2.17].
- Attribution vs all6: quantile +0.77 [+0.52, +1.05], vol +0.34 [-0.19, +0.79] (n.s.), shift +0.05. One loss day, 2025-05-10 (-87.63 EUR; vol_hi with a dropped sell child charged at a less negative hour); post-hoc without it +1.29 [+0.95, +1.69].

## 0.23.0 — 2026-12-20

### Added

- `gridpilot_forecast.xlinks_pruning`: `CausalCandidatePruner` (lock + top M-1 candidates by trailing-mean counterfactual clearing value, warm-up in pool order) and `values_with_duplicates` (`inherit` | `zero`).
- `SimConfig(xlinks_prune_top_m, xlinks_prune_window, xlinks_prune_min_days, xlinks_prune_dup_value)`: the engine shadow-clears the full candidate pool after DA publication (causal scoring) and submits only the selected subset. Default 0 = unchanged v0.22.0 behaviour.
- `packages/simulator/scripts/run_xlinks_pruning_sim.py` -> `XLINKS_PRUNING_SIM.md`, json, daily csv, png. Docs: RESULTS 5t, SIMULATOR, BIDDING, README.
- 8 tests (`packages/forecast/tests/test_xlinks_pruning.py` 6, `packages/simulator/tests/test_sim_xlinks_pruning.py` 2).

### Results (paper only, same harness as 0.18.0-0.22.0)

- Pre-declared primary (price taker, N = 0): **adapt6 - all6 -2.36 EUR/day [95 % CI -4.02, -0.52]** (net 77,205 vs 78,065 EUR per 1 MW unit-year; ext13 78,752; lock 74,295): the causal top-6 rule **loses** to the hand-picked six. adapt6 - ext13 -4.25 [-6.14, -2.45]; adapt6 - lock +8.00 [+6.01, +10.46]. At the 1 GW impact-aware fleet (linear slope PROXY): adapt6 - all6 -1.33 [-2.62, +0.30] (n.s.; net 71,359 vs 71,841).
- Diagnosis: two_cycle is always a duplicate of the lock, so under the pre-declared rule (duplicates inherit the copied schedule's value) it scored as high as the lock and wasted a slot on 356 of 363 days (mean 3.18 distinct alternatives submitted vs 5.36 for all6). POST-HOC, not a headline: with duplicates scored 0 (`xlinks_prune_dup_value="zero"`) adapt6_distinct - all6 is **-0.03 [-0.43, +0.44]** (null) and still -1.91 [-2.54, -1.41] below ext13; it mostly re-selects the all6 members (early 354, p90 342, late 313, p10 308 days). Reading: the ext13 gain comes from submitting *more* alternatives at once, not from picking better ones; a causal 28-day trailing mean cannot predict which extra candidate will win tomorrow.

## 0.22.0 — 2026-12-19

### Added

- Expanded Exclusive Links candidate generators in `gridpilot_forecast.exclusive_links`: `early2`, `late2`, `p25`, `p75` (interpolation PROXY), `vol_hi`, `vol_lo`, `two_cycle`; presets `all6`, `shift`, `quantile`, `vol`, `ext13` via `CANDIDATE_PRESETS` / `resolve_candidates` (lock first, unique, <= 24 per family). Identical schedules stay deduplicated.
- `SimConfig(xlinks_candidates="ext13")` accepts a preset or comma list; CLI `--xlinks-candidates` takes presets. Defaults unchanged (all6).
- `packages/simulator/scripts/run_xlinks_candidates_sim.py` -> `XLINKS_CANDIDATES_SIM.md`, `xlinks_candidates_sim.json`, daily csv, png. Docs: RESULTS 5s, BIDDING, SIMULATOR, README.
- 5 tests (3 in `test_exclusive_links.py`, 2 in `packages/simulator/tests/test_sim_xlinks_candidates.py`).

### Results (paper only, same harness as 0.18.0-0.21.0)

- Pre-declared primary (price taker, N = 0): **ext13 - all6 +1.89 EUR/day [95 % CI +1.44, +2.49]** (net 78,752 vs 78,065 EUR per 1 MW unit-year; lock 74,295). ext13 - lock +12.25 [+9.77, +15.59]. At the 1 GW impact-aware fleet (linear slope PROXY): ext13 - all6 **+2.55 [+1.76, +3.67]**, ext13 - lock +11.76 [+9.12, +14.78] (net 72,770 / 71,841 / 68,489). The gain comes mostly from the quantile and volatility generators; two_cycle was never distinct from the lock.

## 0.21.0 — 2026-12-18

### Added

- `bucket_edges`, `assign_bucket`, `bucket_slopes`, `hourly_impact_series` in `gridpilot_forecast.price_impact`: own price-impact PROXY slope estimated per quintile of the TSO day-ahead residual-load forecast (pre-window edges), giving a per-hour k_t.
- Per-hour k accepted by `solve_day_lp_with_costs(impact_eur_mwh_per_mw=...)` and `impacted_prices` / Exclusive Links clearing; `SimConfig.price_impact_series` replaces the scalar k in settlement, clearing, planning and `price_eff` (adds `impact_k`). A constant series equals the scalar; defaults unchanged.
- `packages/simulator/scripts/run_bucket_impact_sim.py` -> `BUCKET_IMPACT_SIM.md`, `bucket_impact_sim.json`, daily csv, png. Docs: RESULTS 5r, README row and roadmap.
- 5 tests in `packages/forecast/tests/test_bucket_impact.py`.

### Results (paper only, same harness as 0.20.0)

- Bucket slopes (pre-window) 3.68 / 3.17 / 3.33 / 3.14 / 4.07 EUR/MWh per GW from low to high residual load (U-shape; linear 3.57). **Pre-declared 1 GW: lock bucket - lock linear -0.27 [-0.44, -0.10] EUR/day; xlinks bucket - lock bucket +9.08 [+7.02, +11.01] EUR/day** (linear: +9.21). At 2 GW: -0.65 [-0.87, -0.45] and +7.72 [+6.02, +9.11]. The Exclusive Links edge is robust to the bucket slope; the bucket slope costs the unit slightly more because it trades in the steeper outer buckets.

## 0.20.0 — 2026-12-17

### Added

- `solve_day_lp_with_costs(..., impact_eur_mwh_per_mw=k, impact_segments=8)`: plans against the unit's own linear price impact (maximise sum p q - k q^2) with an exact piecewise-linear envelope of the quadratic (segment costs from `impact_segment_costs`). k = 0 leaves the LP unchanged.
- Simulator `SimConfig(impact_aware_planning=True)` and CLI `--impact-aware-planning`: the lock and every Exclusive Links candidate are planned with the same k as the settlement. Default False keeps all published results.
- `packages/simulator/scripts/run_impact_aware_sim.py` (with `--plot-only`) -> `IMPACT_AWARE_SIM.md`, `impact_aware_sim.json`, `impact_aware_sim_daily_net.csv`, `impact_aware_sim.png`. Docs: RESULTS 5q, README row and roadmap.
- 4 tests in `packages/forecast/tests/test_impact_aware_lp.py` (k = 0 identity, segment costs integrate to k q^2, impact-aware plan lowers peak power and beats the taker plan at impacted prices, negative k rejected).

### Results (paper only, same harness as 0.19.0)

- Price taker reproduced (74,295 / 78,065 EUR). **Pre-declared 1 GW: lock aware - taker +1.32 [-0.03, +2.54] EUR/day (not significant); xlinks aware - lock aware +9.21 [+7.06, +11.32] EUR/day** (v0.19.0 straw-man comparison: +11.41). At 2 GW: +6.65 [+4.73, +8.38] and +7.80 [+5.99, +9.20] (v0.19.0: +13.92). The Exclusive Links edge shrinks with fleet size against a fair baseline. Impact-aware candidates do not help Exclusive Links (n.s.).

## 0.19.0 — 2026-12-07

### Added

- `gridpilot_forecast.price_impact`: `residual_load_forecast`, `within_day_slope` (day-demeaned OLS of the price on a regressor, with R²), `per_unit_impact` (k = slope × fleet MW) and `impact_cost` (k·Σq², the exact cash lost to own impact for a fixed dispatch). Only a PROXY slope is used; the caveats are in the docstring.
- `gridpilot_forecast.exclusive_links.impacted_prices`. `clear_exclusive_links(..., impact_eur_mwh_per_mw=k)` values each alternative at its own impacted prices (buys lift, sells depress), so the choice can move to a smaller cycle or to none. k = 0 is the unchanged price taker.
- Simulator: `SimConfig(price_impact_eur_mwh_per_mw=k)` (default 0, so all published results are unchanged). Every settled tick of the agent, the threshold baseline and the PF oracle pays p + k·q. The new action columns `price_eff`, `th_price_eff` and `pf_price_eff` are used for P&L, and the kill-switch equity uses the impacted price. CLI `--price-impact`.
- `packages/simulator/scripts/run_price_impact_sim.py` (with `--plot-only`) → `PRICE_IMPACT_SIM.md` inputs `price_impact_sim.json`, `price_impact_sim_daily_net.csv`, `price_impact_sim.png`. Docs: RESULTS 5p, SIMULATOR, README row and roadmap.
- 5 tests: `packages/forecast/tests/test_price_impact.py` (4: slope recovery under day-level shifts, cash identity, impacted-price signs and k = 0, value drop = k·Σq² with a choice flip and full rejection) and 1 in `packages/simulator/tests/test_sim_fan_calibration.py` (k = 0 reproduces the default, the cost_aware dispatch is unchanged and its net falls by exactly k·Σq², Exclusive Links with impact accepts no more days, config validation).

### Results (paper only, 2025-11-01 → 2026-10-30, same harness as 0.18.0)

- The slope proxy is 3.57 €/MWh per GW, estimated on 24,840 pre-window hours (in-window check 4.00).
- Price taker reproduced: lock 74,295 €, xlinks 78,065 €. At 100 MW the lock gives 73,666 € and xlinks 77,474 €. At the **pre-declared 1,000 MW the lock gives 68,009 € (−8.5 %) and xlinks 72,163 € (−7.6 %), xlinks − lock +11.41 [+8.99, +14.29] €/day**. At 2,000 MW the figures are 61,724 € / 66,790 € and +13.92 [+11.28, +16.80] €/day.
- Under impact, xlinks picks the one-EFC candidate more often (29 → 41 → 58 days), runs fewer cycles (455.7 → 393.8 EFC) and rejects more days (7 → 13 → 32).
- The widening gap is an upper bound, because the lock LP ignores its own impact. Impact-aware clearing is −88 € against repricing the taker choice at 500 MW, because of SoC path dependence.
- Defaults unchanged (price taker).

## 0.18.0 — 2026-12-06

### Added

- `gridpilot_forecast.exclusive_links`: EPEX Exclusive Links family for a battery. `build_alternative` (exclusive BUY parent on a candidate's charge hours + one single-period SELL child per discharge hour, limits so the alternative's value = cash − m × (fee + slip + wear) × throughput), `build_exclusive_links` (distinct two-sided candidates only; enforces the EPEX SDAC limits of 24 exclusive blocks, 25 children per parent, 200 children), `clear_exclusive_links` (price-taking EUPHEMIA 5.4.1 / 5.4.2 acceptance: in-the-money children, at most one parent, maximum surplus, ties keep the lock), `apply_exclusive_outcome`, `candidate_price_paths` (lock, early, late, p10, p90, one_cycle).
- Simulator: `policy="exclusive_links"` with `SimConfig(xlinks_candidates=...)` (reuses `spread_margin_mult`, `spread_sell_floor`). Candidates are solved at the 12:00 gate from the same fan and projected SoC, the family clears at the 13:00 DA-publication tick. The run JSON gains `exclusive_links.log`, events gain `exclusive_links_clearing`. CLI `--policy exclusive_links --xlinks-candidates`.
- `packages/simulator/scripts/run_exclusive_links_sim.py` (with `--plot-only`) → `EXCLUSIVE_LINKS_SIM.md` inputs `exclusive_links_sim.json`, `exclusive_links_sim_daily_cash.csv`, `exclusive_links_sim_daily_net.csv`, `exclusive_links_sim.png`. Docs: RESULTS 5o, BIDDING, SIMULATOR, README row and roadmap.
- 6 tests: `packages/forecast/tests/test_exclusive_links.py` (5) and 1 in `packages/simulator/tests/test_sim_fan_calibration.py` (lock-only margin-0 family reproduces the lock; accepted value never below the lock candidate's; config validation).

### Results (paper only, 2025-11-01 → 2026-10-30, ex-ante `lag1-res` ML fans replayed, same harness as 0.17.0)

- The lock reproduces 74,295 €.
- Pre-declared six candidates, m = 1: net **78,065 €, +10.36 [+8.27, +12.83] €/day** (90 % block bootstrap on daily net); market cash alone +9.07 [+6.98, +11.28] €/day; PF capture 89.0 % → 93.5 %; lock kept on 131 of 355 accepted days; 0 net-loss days; imbalance proxy 3.6 MWh. Lock only +0.90, lock ± 1 h +5.05, six candidates m = 0 +9.59 €/day.
- Price taker, no paradoxical rejection and no SAB fee are ASSUMED. Recommended variant where an SAB portfolio exists; the lock stays the default.

## 0.17.0 — 2026-12-05

### Added

- `gridpilot_forecast.block_orders`: `BlockOrder` (sense, one limit, per-hour volumes, fill-or-kill; surplus and VWAP), `sdac_min_price` (−500 €/MWh, −600 from delivery 29 May 2026; max +4,000), `build_spread_family(plan, hours, costs, margin_mult, sell_floor)` (locked plan → parent BUY on charge hours + child SELL on discharge hours with limits chosen so family surplus = cycle cash − margin), `clear_linked_pair` (price-taking EUPHEMIA 5.4.1 acceptance: none / parent only / both, welfare-max) and `apply_outcome`.
- Simulator: `policy="spread_blocks"` with `SimConfig(spread_margin_mult, spread_sell_floor)`. Families are built at the 12:00 gate, cleared at the 13:00 DA-publication tick, and the outcome is written into the schedule. One-sided days keep the lock. The run JSON gains `spread_blocks.log`, and events gain `spread_block_clearing`. New CLI options `--policy spread_blocks --spread-margin`.
- `packages/simulator/scripts/run_spread_blocks_sim.py` (with `--plot-only`) writes `SPREAD_BLOCKS_SIM.md` inputs `spread_blocks_sim.json`, `spread_blocks_sim_daily_cash.csv`, `spread_blocks_sim_daily_net.csv` and `spread_blocks_sim.png`. Docs: RESULTS 5n, BIDDING, SIMULATOR, README row and roadmap.
- 6 tests: `packages/forecast/tests/test_block_orders.py` (5) and 1 in `packages/simulator/tests/test_sim_fan_calibration.py` (margin 0 reproduces the lock; an unaffordable margin rejects every two-sided family).

### Results (paper only, 2025-11-01 → 2026-10-30, ex-ante `lag1-res` ML fans replayed, same harness as 0.16.0)

- The lock reproduces 74,295 €.
- Pre-declared m = 1: net 74,434 €, **+0.38 [+0.16, +0.65] €/day** (90 % block bootstrap on daily net). 9 of 362 families were rejected: exactly the lock's 9 net-loss days (−139.9 €). Every other day is identical, and net-loss days fall from 9 to 0. Market cash alone is −0.17 [−0.46, +0.03] €/day, so the gain is avoided ASSUMED wear. m = 0 +0.21, m = 0.5 +0.35, m = 2 −0.88, m = 5 −13.20 €/day.
- Price taker and no paradoxical rejection are ASSUMED. The lock stays the default.

## 0.16.0 — 2026-12-04

### Added

- `gridpilot_forecast.fill_learning`: `build_shaded_anchored_curves(fan, plan, k, power_mw)` bids the locked plan's netted MW with fan-scaled limits (charge ≤ P50 + k (P90 − P50), discharge ≥ P50 − k (P50 − P10); k = inf = price-taking lock; no offers in hold hours), `replay_day(...)` clears curves against realised prices with SoC limits and the simulator's net cost terms, and `FillLearner` (causal follow-the-leader over a shade grid scored on the last 60 public delivery days with their own fan, plan and realised start SoC; lock fallback below 10 days; ties → larger k; end-of-day energy vs the lock valued at η_d × the day's median price, ASSUMED).
- Simulator: `policy="anchored_bids"` with `SimConfig(anchored_shade=<k>|"learned", anchored_grid, anchored_lookback_days, anchored_min_days)`, validated. The run JSON gains `anchored_shade`, `anchored_log` and `anchored_learner_log`. New CLI options `--policy anchored_bids --anchored-shade`.
- `packages/simulator/scripts/run_anchored_bids_sim.py` (with `--plot-only`) writes `benchmarks/ANCHORED_BIDS_SIM.md` inputs `anchored_bids_sim.json`, `anchored_bids_sim_daily_cash.csv` and `anchored_bids_sim.png`. docs RESULTS 5m, BIDDING, README row and roadmap.
- 4 tests: `packages/forecast/tests/test_fill_learning.py` (3) and 1 in `packages/simulator/tests/test_sim_fan_calibration.py` (k = inf reproduces the lock; learned falls back, then logs).

### Results (paper only, 2025-11-01 → 2026-10-30, ex-ante `lag1-res` ML fans replayed, same harness as 0.15.0)

- The lock reproduces 74,295 €, and anchored k = inf reproduces it exactly.
- **Negative: every fixed limit loses versus the price-taking lock.** k = 4 −0.75 [−2.30, 0.59], k = 2 −5.19 [−8.07, −2.36], k = 1 −37.55, k = 0.5 −82.42, k = 0 −149.60 €/day (fill share 0.24, 49 loss days). Forecast errors move whole days, so per-hour limits break charge/discharge pairs.
- The pre-declared learned arm picks k = inf on 241, 4 on 97 and 2 on 25 days (10 fallback days). Its market cash is identical to the lock; the net is 74,305 vs 74,295 € (+10 € from 0.1 % less wear). This is a tie. The lock stays the default.

## 0.15.0 — 2026-12-03

### Added

- `gridpilot_forecast.cvar_lp.fan_residual_scenarios(p50, past_fans, realised, n_days=60, min_days=10)` builds CVaR scenarios as the forecast P50 for D plus the last N public daily forecast errors, by Berlin clock hour.
- Simulator: `SimConfig(cvar_scenarios="history"|"fan_residual")`, validated, with a causal fallback to `history` below 10 scored days. The run JSON gains `cvar_scenarios` and `cvar_log`. New CLI option `--cvar-scenarios`.
- `packages/simulator/scripts/run_cvar_fan_sim.py` writes `benchmarks/CVAR_FAN_SIM.md`, `cvar_fan_sim.json`, `cvar_fan_sim_daily_cash.csv` and `cvar_fan_sim.png`.
- 3 tests: `packages/forecast/tests/test_cvar_fan_residual.py` (2) and 1 in `packages/simulator/tests/test_sim_fan_calibration.py`.

### Results (paper only, 2025-11-01 → 2026-10-30, ex-ante `lag1-res` ML fans replayed, same harness as 0.14.0)

- The lock reproduces 74,295 €. Fan-residual scenarios beat history scenarios by +12.56 [8.30, 16.70] €/day at λ0 and +13.79 [6.70, 20.47] €/day at λ2.
- Fan-residual λ0 makes 75,028 €, +1.90 [0.47, 4.27] €/day versus the lock. **The pre-declared fan-residual λ2 makes 71,182 €, −10.57 [−12.93, −8.18] €/day versus the lock (negative).** Loss days fall 3 → 1, the worst day −14.4 → −3.1 € and EFC 479 → 442. The worst-5 %-days mean falls 15.1 → −0.2 €/day because the arm idles on 20 days. λ5 loses −18.52 €/day.
- The ID re-opt layer is not stacked (the ID = DA proxy would overwrite the lock). The lock stays the default DA policy.
- Docs: RESULTS 5l, CVAR, SIMULATOR and README.

## 0.14.0 — 2026-12-01

### Added

- `packages/forecast/src/gridpilot_forecast/fan_calibration.py`: `OnlineFanCalibrator` (online conformal quantile tracking per tail, one update per delivery day against the band actually applied, P50 unchanged), `make_calibrator`, `fan_scores` (coverage, tail misses, width, pinball), `pinball`.
- Simulator: `SimConfig(forecast="precomputed", precomputed_fans=...)` replays stored daily fans; `SimConfig(fan_calibration="none"|"quantile_tracking", fan_calibration_lr=48.0)` calibrates causally at each gate (a day's fan is scored only once its prices are public); run JSON gets `fan_calibration` (margins path) and `raw_forecasts`. CLI `--fan-calibration`, `--fan-calibration-lr`.
- `packages/simulator/scripts/run_fan_calibration_sim.py` → `benchmarks/FAN_CALIBRATION_SIM.md`, `fan_calibration_sim.json`, `fan_calibration_sim.png`.
- 8 tests (`packages/forecast/tests/test_fan_calibration.py`, `packages/simulator/tests/test_sim_fan_calibration.py`).

### Results (paper only, 2025-11-01 → 2026-10-30, ex-ante `lag1-res` ML fan, same harness as 0.13.0)

- ML reference reproduces 74,295 €. Quantile tracking (lr 48 €/MWh per day, pre-declared) lifts P10–P90 coverage 74.8 % → 79.4 % (above-P90 misses 14.7 % → 10.2 %), width 75.9 → 91.6 €/MWh.
- **No P&L gain**: lock unchanged by construction; quantile bids −0.18 [−1.40, 0.86], water-value bids −1.18 [−3.32, 1.02] €/day vs raw; lr 120 worse (−0.78 / −2.26). A first, hour-by-hour update variant missed the target (coverage 0.772 / 0.751 / 0.708) and was replaced before publishing.
- Docs: RESULTS 5k, SIMULATOR, README.

## 0.13.0 — 2026-11-30

### Added

- `gate_forecast.lag_fundamentals(panels, vintage)` with vintages `latest` (unchanged), `lag1-res` (wind/solar forecasts for D replaced by those issued for D-1, public at the 12:00 D-1 gate), `lag1-all` (load lagged too) and `none` (price-only ML); derived panels (`wind_fc`, `residual_load_fc`) rebuilt, gaps not filled. Publication deadlines cited: Reg. (EU) 543/2013 Art. 6(1)(b)/6(2)(b) and Art. 14(1)(d)/14(2)(d).
- Simulator CLI `--fundamentals-vintage latest|lag1-res|lag1-all|none` (with `--forecast ml`).
- `packages/simulator/scripts/run_fundamentals_vintage_sim.py` → `benchmarks/FUND_VINTAGE_SIM.md`, `fund_vintage_sim.json`, `fund_vintage_sim.png`, `fund_vintage_daily_*.csv`.
- 4 tests in `packages/simulator/tests/test_sim_fund_vintage.py`.

### Results (paper only, 2025-11-01 → 2026-10-30, same harness as 0.12.0)

- `latest` reproduces 79,130 €. `lag1-res` 74,295 € (−13.07 [−16.13, −10.23] €/day), `lag1-all` 72,556 €, price-only 74,475 €; `lag1-res` − price-only −0.28 [−2.77, 2.51] €/day. The v0.12.0 fundamentals gain depends on same-day forecasts for D; the strictly ex-ante ML figure is 74.3–74.5 k€ (89 % of PF), still about +14 k€/yr over rolling 90-day quantiles (60,371 €).
- Docs: RESULTS 5j, METHODOLOGY caveat now quantified (and corrected: the forecast for D uses TSO forecasts *for* D), SIMULATOR, README.

## 0.12.0 — 2026-11-29

### Added

- `packages/forecast/src/gridpilot_forecast/gate_forecast.py`: `published_history(prices, gate_ts, info_set)` (`strict` = hours before the gate tick, the pre-0.12 behaviour; `published` = all of D-1, public since ~12:45 on D-2, never any hour of D), DST-safe `delivery_start_for_gate()`, `fundamentals_from_cache()` and `MLGateForecaster`, the published ML ensemble (LEAR-lite + quantile GBM, TSO day-ahead fundamentals, rolling CQR, 90-day lookback, weekly refits) behind a `fan(history, hours)` interface with a look-ahead assertion.
- Simulator: `SimConfig(forecast="ml", info_set="strict"|"published", fundamentals=...)`, `gridpilot-sim run --forecast ml --info-set published` (historical scenario only; `ml` requires `published`). Run JSON gets `info_set` and `risk.net_drawdown_breached`.
- `packages/simulator/scripts/run_ml_forecast_sim.py` with results in `packages/simulator/benchmarks/ML_FORECAST_SIM.md` / `ml_forecast_sim.json` / `ml_forecast_sim.png`; diagnostic `packages/simulator/scripts/diag_batch_reopt.py` with `diag_batch_reopt.json`.
- 8 tests (+1 slow test behind `GRIDPILOT_RUN_SLOW=1`) in `packages/simulator/tests/test_sim_gate_forecast.py`.

### Fixed

- Delivery-day arithmetic at gate closure: `delivery_day + 24 h` started the delivery day at 01:00 after the spring DST change and at 23:00 of D-1 on the autumn change, and a fixed 24-hour range ignored 23- and 25-hour days. Calendar arithmetic is used now (`delivery_start_for_gate`, `clock.gate_closure_for`). On the 12-month window the rolling-90 arm reproduces the v0.10.0 figures to the cent, so the fix did not move any published number.
- Post-run drawdown check: the net equity path was replayed into the in-loop `RiskManager`, whose peak already held the in-loop maximum, so year-long runs were reported as `killed` although no trade had been blocked (e.g. `efc_budget_sim.json`). A fresh manager is used; `killed` now reports only the in-loop switch that blocks dispatch, and `net_drawdown_breached` the post-run check.

### Results (paper only, 2025-11-01 → 2026-10-30, 1 MW / 2 MWh, sourced fee, wear 5 €/MWh ASSUMED)

- ML forecast locked at gate closure: **79,130 €** net after wear and fee (94.8 % of the 83,463 € perfect-foresight oracle), P50 MAE 16.62 €/MWh, P10–P90 coverage 71.0 %, vs rolling 90-day quantiles **60,183 €** (strict) / **60,371 €** (published). ML − rolling90 (published): **+52.60 [41.45, 64.47] €/day** (7-day block bootstrap, 90 % CI). Seeing all of D-1 adds only +0.52 [0.07, 1.09] €/day to the rolling forecaster; 100 warm-up days change the ML arm by −0.73 [−2.41, 0.32] €/day (not significant).
- The simulator ML figure is **13.7 k€ above** the published batch ML path (65,473 €). The diagnostic shows why: the batch strategy re-solves the LP every hour of D with the realised current-hour price pinned. Solved once per day in the same harness it earns **78,762 €** (472 vs 411 cycles), close to the simulator. Hourly re-solving inside a day-ahead schedule is not something a DA bidder can do and costs money here; the 65,473 € figure stays published as a conservative batch number, labelled.
- Caveat: TSO day-ahead wind/solar forecasts are due by 18:00 Brussels time on D-1 (Reg. (EU) 543/2013 Art. 14(1)(d)), after the 12:00 gate, and the cache holds the latest revision. Both ML figures (batch and simulator) may therefore use slightly more information than a bidder had at 12:00. Not quantified (needs forecast vintages).

## 0.11.0 — 2026-11-23

### Added

- `packages/forecast/src/gridpilot_forecast/asset_value.py`: `lifecycle_asset(..., terminal="none"|"marginal"|"remaining_life", augment=False, aug_cost_factor=1.0)` and `terminal_value_eur()`. Same SoH path and cash interpolation as `degradation.lifecycle`; `terminal="none"` without augmentation reproduces it exactly.
- `packages/forecast/scripts/run_asset_value.py` with results in `ASSET_VALUE.md` / `asset_value.json` / `asset_value.png`. Re-values the stored SoH re-runs in `degradation_sweep.json` and `warranty_variants.json` (no LP re-solved, runs in seconds).
- 4 tests (`packages/forecast/tests/test_asset_value.py`).

### Results

- Published market-only NPVs reproduced exactly (max |diff| 0 €).
- Wear sweep, 50 % cycle share: addend 0 − 5 = +34,433 € (market only) → +28,394 € (marginal SoH credit) → +4,238 € (remaining-life stress test); augmentation + marginal +30,069 €. Best addend stays 0 except under remaining life (1.63 at 50 %, flat 0–1.63; 10 at 75 %). The preset 5 is never best.
- Warranty Part A, nameplate − EFC basis: bank +19,702 → +17,416 € (marginal) / +8,271 € (remaining life); shadow 5 +17,641 → +15,746 / +8,165 €. Overstated by 12–58 %, still positive.
- Decision: report lifecycle NPVs with the `marginal` terminal term (consistent with the physics wear addend) and keep `remaining_life` as a stress test. Defaults unchanged. Paper trading only.

## 0.10.0 — 2026-11-21

### Added

- Warranty contract variants in `packages/forecast/src/gridpilot_forecast/degradation.py`: `EfcBudget(basis="efc"|"nameplate_discharge", reset="none"|"annual")`, `start_warranty_year()`, `warranty_units()` and `lp_caps()`; `solve_day_lp_with_costs(..., max_discharge_mwh=None)`. Defaults reproduce 0.8.0/0.9.0 exactly.
- `packages/forecast/scripts/run_warranty_variants.py` with results in `WARRANTY_VARIANTS.md` / `warranty_variants.json` / `warranty_variants.png`. Part A uses the 0.8.0 lifecycle; Part B runs the three Energy-Charts years back to back with SoC carried over and SoH updated yearly.
- Warranty budget wired into the simulator: `SimConfig(efc_budget, efc_lambda_max, warranty_units_per_year, warranty_daily_max, warranty_basis, warranty_reset)` and `gridpilot-sim run --efc-budget none|flat|bank|shadow ...` (`cost_aware` only). The run JSON gets a `warranty_budget` block.
- Simulator fidelity options: `--forecast rolling90` (causal rolling 90-day hour-of-day quantiles), `--start/--end/--warmup-days` for historical runs (`Scenario.history` is visible to the forecaster only), `project_soc` (default on; `--gate-soc` restores the old behaviour).
- `packages/simulator/scripts/run_efc_budget_sim.py` with results in `packages/simulator/benchmarks/EFC_BUDGET_SIM.md` / `efc_budget_sim.json`.
- 9 tests (`packages/forecast/tests/test_warranty_variants.py`, `packages/simulator/tests/test_sim_efc_budget.py`).

### Fixed (simulator)

- At 12:00 D-1 the new D+1 plan replaced the whole plan dict, so hours 12:00–23:00 of every delivery day were never traded. The locked rest of today is now kept (the same fix applies to bid curves, CVaR, ID re-opt and the threshold baseline).
- D+1 was planned from the SoC at gate closure; it now starts from the SoC that the locked D plan reaches at midnight.
- Simultaneous charge and discharge from the LP (at negative prices) is netted as in `settle_locked_schedule`; before, a full historical year crashed in `apply_dispatch`.
- The synthetic demo in `packages/simulator/examples/` was regenerated: ML net 150.37 → 383.52 € (PF oracle unchanged at 546.42 €).

### Results

- Part A: the nameplate-discharge basis raises 15-y NPV from 559,215 to 578,917 € (bank) and from 568,009 to 585,650 € (shadow 5). It allows 383 vs 364 EFC in year 1 and 535 vs 364 at SoH 0.7, and SoH ends at 78.3 / 78.6 % (below the 80 % EoL). Year-1 +2.25 [1.30, 3.15] / +2.57 [1.36, 4.00] €/day.
- Part B: the annual reset is identical to the cumulative bank (< 0.01 €/day), because the bank is empty at every anniversary. Nameplate − efc: +3.35 [2.74, 3.99] (bank), +3.63 [2.84, 4.45] €/day (shadow 5).
- Simulator: matches the batch backtest within 0.3–0.7 % (wear 5, no budget 69,303 € / 456.0 EFC vs 69,535 € / 457.8). Bank keeps 362–363 EFC. Shadow 5 on top of the 5 €/MWh preset: −4.84 [−8.90, −1.07] €/day vs bank. At the physics addend, shadow vs bank is +2.75 [−2.13, 6.21] €/day, **not significant**.
- Decision: model the warranty in the contract's own form; the defaults (`efc`, `none`, preset 5) stay. Paper trading only.

## 0.9.0 — 2026-11-20

### Added

- Walk-forward (out-of-sample) selection of warranty-budget policies: `packages/forecast/src/gridpilot_forecast/policy_selection.py` (`Candidate`, `select_policy`, `bisect_addend`, `walk_forward_splits`, `regret`). The selection rule is fixed in advance: highest mean 15-y NPV among candidates that meet 365 EFC in every calibration window. Regret is undefined (n/a) when the chosen policy breaks the warranty on the test window.
- `packages/forecast/scripts/run_efc_oos.py` with results in `EFC_OOS.md` / `efc_oos.json` / `efc_oos.png`. Three DE-LU day-ahead years from the public Energy-Charts cache (W1 2023-11-01 → 2024-10-30, W2 2024-11-01 → 2025-10-30, W3 = the v0.8.0 window), splits W1 → W2, W2 → W3 and W1+W2 → W3, λ_max grid {2.5, 5, 10, 20}. Same lock, sourced fee, SoH re-runs and lifecycle as 0.8.0.
- 4 unit tests (`test_policy_selection.py`).

### Results

- W3 reproduces the 0.8.0 numbers (bank 559,215 €, shadow ≤5 568,009 €, proxy 559,153 €).
- The constant addend bisected to 365 EFC is 10.93 / 14.79 / 8.79 €/MWh in W1 / W2 / W3. Carried forward it breaks the warranty in W2 (435 EFC) and under-uses it in W3 (280 EFC, regret 51,964 €; expanding split 325 EFC, regret 22,775 €). The addend-10 proxy breaks the assumed warranty in W1 (408) and W2 (450 EFC).
- The budget-only pool picks shadow ≤5 on every split, and it is the best compliant policy on every test window (regret 0). Its edge over the plain bank on the test windows is +0.67 [−0.71, 2.08] €/day (W2) and +2.92 [−2.05, 6.76] €/day (W3). **Not significant.**
- Decision: budgets, not a tuned addend, should enforce a warranty. `bank` stays the conservative default; shadow λ_max = 5 is the out-of-sample pick. The published preset stays 5. Paper trading only.

## 0.8.0 — 2026-11-17

### Added

- Warranty EFC cap as an explicit LP constraint: `solve_day_lp_with_costs(..., max_throughput_mwh=None)` (default unchanged) and `EfcBudget` (`flat` / `bank` / `shadow`) in `packages/forecast/src/gridpilot_forecast/degradation.py`. Causal allocation of an annual budget; nothing looks ahead.
- `packages/forecast/scripts/run_efc_cap.py` with results in `EFC_CAP.md` / `efc_cap.json` / `efc_cap.png`. Same window (8,736 h), climatology lock, sourced fees, SoH re-runs and 15-y lifecycle as 0.7.0. ASSUMED warranty: 365 EFC/yr, ≤ 2 EFC/day.
- 3 unit tests (`test_efc_cap.py`).

### Results (no significant gain)

- The addend-10 proxy reproduces 559,153 €. Physics 1.63 + banked budget **559,215 €** (364/364 EFC). Flat 1 EFC/day cap 554,890 €. Banked + shadow addend ≤5 **568,009 €** (≤10 556,130; ≤20 554,965). Hindsight constant addend 8.77 563,929 €.
- Year-1 daily cash vs proxy: banked +0.50 [−3.33, 4.57], shadow ≤5 +3.42 [−2.13, 8.39] €/day. Both CIs include 0, and λ_max was picked in-sample. The explicit cap meets the warranty at the proxy's value with no tuning. The published preset stays 5.

## 0.7.0 — 2026-11-16

### Added

- Degradation-aware dispatch: `packages/forecast/src/gridpilot_forecast/degradation.py` (`FadeModel.from_lifetime`, `physics_wear_addend`, `cabinet_cost_eur_per_kwh`, `lifecycle`, `interp_by_soh`). Sourced inputs: NREL/TP-6A40-93281 (2025) cabinets 210 $/kWh in 2024, mid index 0.92 for 2026, 15-y lifetime at ~1 cycle/day; ECB 2024 USD/EUR 1.0824. Fade split, EoL 80 %, discount 7 % are ASSUMED.
- `packages/forecast/scripts/run_degradation_sweep.py` with results in `DEGRADATION_SWEEP.md` / `degradation_sweep.json` / `degradation_sweep.png`. `docs/DEGRADATION.md`.
- 4 unit tests (`test_degradation.py`).

### Results

- Addend 5 reproduces the published climatology lock exactly (60,379 €).
- 15-y NPV of market cash with SoH feedback: addend 0 **616,202 €** · physics 1.63 **605,679 €** · preset 5 **581,768 €** · 10 **559,153 €** · 20 **467,459 €**. Year-1 EFC 627 / 561 / 458 / 346 / 212.
- Year-1 daily cash addend 0 vs 5: +14.63 [8.05, 22.49] €/day. No interior optimum under linear fade. Holding ~1 EFC/day needs ~10 €/MWh. The published preset stays 5 for comparability, and a warranty EFC cap is the next step.

## 0.6.0 — 2026-11-15

### Added

- Inter-day water value. `solve_day_lp_with_costs`, `day_lp_objective` and `water_value_on_path` accept `terminal_value_eur_mwh` (default 0, so earlier results are unchanged). New `next_day_index` (DST-aware), `extended_horizon_schedule` (lock day D of a 48-h LP) and `multiday_water_values` (water values on [P50 D, proxy D+1]). `evaluate_day(..., p50_next=...)` adds `schedule_48h` and `water_value_bid_48h`.
- `packages/forecast/scripts/run_multiday_water_value.py` with results in `MULTIDAY_WATER_VALUE.md` / `multiday_water_value.json`. Same climatology window (8,736 h), sourced fees, and an ORACLE realised-D+1 upper-bound arm.
- 4 unit tests (`test_multiday_water_value.py`).

### Results (honest negative)

- The 24-h baselines reproduce exactly (lock 60,379 €, water-value bids 30,675 €).
- 48-h lock 60,349 € (−0.08 [−0.25, 0.00] €/day). 48-h water-value bids 30,689 € (+0.04 [−1.79, 1.81] €/day, 178 vs 212 cycles).
- ORACLE realised D+1 lock 56,613 € (−10.35 [−18.81, −4.24] €/day).
- The lock ends every day at the SoC floor either way. Terminal SoC is not the source of the bid-vs-lock gap. Decision: the price-taking lock stays the default DA policy.

## 0.5.0 — 2026-11-14

### Added

- Water-value reservations on gate-closure bid curves: remaining-day cost-aware LP finite difference on the P50 path, bids centred on `η_c · wv − add` / `wv / η_d + add` with the existing fan width. Intra-day only (no terminal SoC value). Simulator hook `--policy water_value_bids`.
- Same-window climatology re-run (2025-11-01 → 2026-10-30, 8,736 h, sourced fees): water-value bids **30,675** € vs locked schedule **60,379** € (**did not beat** the lock, **−81.60 [−99.12, −61.52]** €/day) and vs myopic quantile bids **13,082** € (**improved**, **+48.33 [39.45, 58.87]** €/day). Cycles 212 vs 151 myopic vs 458 locked. Not a re-run of the published cost-aware ML 65,473 € path. The 2026-11-10 ML price-only bid figures were left unchanged (no new walk-forward).

### Documentation

- README, `docs/RESULTS.md`, `docs/BIDDING.md`, `docs/METHODOLOGY.md`, `docs/SIMULATOR.md`, `docs/GLOSSARY.md`, `docs/FAQ.md`, `docs/limitations.md`, and `docs/index.md` updated with the measured water-value result (honest negative vs the lock, honest improvement vs myopic curves).

## Documentation (2026-11-11)

These docs shipped on 0.4.0 as commit `308bb11`; recorded here so the changelog stays dated.

### Documentation (2026-11-11)

- Richer umbrella README: what GridPilot is and is not, architecture diagram, package table, consolidated results, quickstart and Docker, data licences, sourced fee table, limitations and roadmap.
- New guides: `docs/ARCHITECTURE.md`, `docs/METHODOLOGY.md`, `docs/RESULTS.md`, `docs/GLOSSARY.md`, `docs/FAQ.md`, `docs/index.md`.
- Expanded `CONTRIBUTING.md`. This changelog. Package READMEs link back to the docs index. `docs/limitations.md` refreshed so it no longer contradicts the fundamentals / CQR work.

## 0.4.0 — 2026-11-10

Single public repository. Former sibling packages live under `packages/` and install from the root (`pip install -e ".[dev,ui]"`).

### Added

- Umbrella layout, methods notes, assumptions, and contributing guidelines (`70de190` and related early commits).
- `packages/core`: battery model, `Strategy` protocol, threshold and perfect-foresight baselines, `PaperAgent`, risk limits, P10/P50/P90 daily paper PnL (`fd8700a` and subtree merge).
- `packages/data`: Energy-Charts, replay, and optional ENTSO-E adapters (`8129e96` and subtree merge).
- `packages/risk`: block-bootstrap scenario cash, historical VaR/CVaR, kill-switch hooks (`1ae71d9` and subtree merge).
- `packages/strategies`: climatology forecast-driven and risk-aware LPs with walk-forward evaluation (`6595ae8` and subtree merge).
- `packages/forecast`, `packages/backtest`, and `packages/dashboard` under the umbrella (`691463e`).
- Day-ahead load/solar/wind features, rolling CQR, and the 12-month paper backtest (`97274a6`).
- Near-live paper pilot and accuracy check (`d818901`).
- Assumed fee / slippage / degradation accounting, Mondrian CQR, and equity curves (`76313f5`).
- Cost-aware dispatch LP, tight Mondrian CQR, and a live-pilot fee toggle (`ff98710`).
- Sourced DE-LU fee catalog and a cost-aware re-run under that preset (`6fcc640`).
- Monorepo install: core, data, risk, and strategies merged into one root package (`25d41b0`, after subtree commits `87dd8eb`, `3ecba25`, `62f4895`, `a47467e`).
- `packages/simulator`: tick replay, CLI (`gridpilot-sim`), Streamlit, HTML/PNG report, Docker (`b4355bc`).
- SDAC-style gate-closure bid curves and a same-fan backtest (honest negative versus the locked schedule) (`4acb9fc`).
- Post-DA re-optimisation and a labelled ID / imbalance layer (proxy-only; no public ID or official reBAP series) (`d200be5`).
- Cost-aware CVaR LP and a return-versus-CVaR frontier (`97ee530`).
- Simulator hooks for bid curves, ID re-opt, and CVaR policies (`c61da4b`).

### Notes

- No `.github/workflows` are part of this history (the org token has no workflow scope).
- No release claims real-money performance.

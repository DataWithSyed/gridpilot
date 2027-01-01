# GridPilot

**Open paper-trading agent stack for electricity markets.** One public repository ([DataWithSyed/gridpilot](https://github.com/DataWithSyed/gridpilot)): public data in, a forecast, a risk-limited schedule or bid curve, and paper evaluation out.

Version **0.12.0**. Documentation index: [`docs/index.md`](docs/index.md).

> **Paper trading only.** GridPilot does **not** connect to a power exchange or broker, does **not** place or sign real orders, and does **not** claim real-money performance. The “live” package is a near-live **paper** pilot on public Energy-Charts prices. Star counts are not a project goal in these docs.

## What it is (and is not)

**It is** a research stack for a German DE-LU day-ahead paper battery (illustrative **1 MW / 2 MWh**): Energy-Charts / SMARD prices and day-ahead load/solar/wind forecasts, walk-forward P10/P50/P90 forecasting, cost-aware and CVaR dispatch LPs, SDAC-style bid curves, a labelled post-DA re-optimisation layer, walk-forward backtests, a tick simulator, and a Streamlit view.

**It is not** an execution venue, an EMS product with live order routing, or a measured intraday / official reBAP study. Published coverage is still **below 80%**. Degradation is still an **ASSUMED 5 €/MWh**. Gate-closure bid curves still **trail the locked schedule** even after water-value reservations (they do beat myopic P10/P50/P90 curves). Those limits are documented, not papered over.

## Architecture

Public data flow through the packages in this order: **data → forecast → risk → strategies → backtest / live / simulator → dashboard**. `packages/core` is the shared paper runtime (battery, strategy interface, limits).

```mermaid
flowchart LR
  subgraph ingest ["packages/data"]
    EC[Energy-Charts DE-LU DA<br/>CC BY 4.0]
    RP[Replay / cache]
  end

  FC[packages/forecast]
  RK[packages/risk]
  ST[packages/strategies]

  subgraph runtime ["packages/core"]
    PA[PaperAgent]
  end

  BT[packages/backtest]
  LV[packages/live]
  SIM[packages/simulator]
  UI[packages/dashboard]

  EC --> RP --> FC
  RP --> ST
  FC --> PA
  ST --> PA
  RK --> PA
  PA --> BT --> UI
  PA --> LV --> UI
  PA --> SIM --> UI
```

Day-ahead decisions for delivery day **D** are locked at **12:00 Europe/Berlin on D-1**. Forecasts do not see realised D prices. Perfect foresight is an oracle baseline only. Design detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), methods: [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md).

## Packages

Install once from the repo root. Entry points below assume `pip install -e ".[dev,ui]"`.

| Package | Purpose | Entry points / CLI |
| --- | --- | --- |
| [`packages/data`](packages/data/README.md) | Energy-Charts, replay, optional ENTSO-E adapters | Library (`EnergyChartsAdapter`, `ReplayAdapter`) |
| [`packages/forecast`](packages/forecast/README.md) | LEAR-lite + quantile GBM, CQR, cost-aware / CVaR LPs, bid curves, ID layer | Scripts under `packages/forecast/scripts/` (e.g. `run_cost_aware_tight_mondrian.py`) |
| [`packages/risk`](packages/risk/README.md) | Block-bootstrap scenario cash, historical VaR / CVaR, limit hooks | Library |
| [`packages/strategies`](packages/strategies/README.md) | Climatology forecast-driven and risk-aware LPs | Library |
| [`packages/core`](packages/core/README.md) | Battery physics, `Strategy` protocol, `PaperAgent`, cycle / drawdown limits | Library |
| [`packages/backtest`](packages/backtest/README.md) | Walk-forward harness, sourced fees, equity figures | `gridpilot-backtest` |
| [`packages/live`](packages/live/README.md) | Near-live ex-ante paper pilot and next-day schedule | `gridpilot-live-pilot` · `packages/live/scripts/run_live_pilot.py` |
| [`packages/simulator`](packages/simulator/README.md) | Tick-by-tick paper replay, Streamlit, HTML/PNG report, Docker | `gridpilot-sim run` · `gridpilot-sim dashboard` · `gridpilot-sim report` |
| [`packages/dashboard`](packages/dashboard/README.md) | Streamlit ops view of backtest / calibration outputs | `streamlit run packages/dashboard/app.py` |

## Consolidated results (paper only)

Figures are copied from committed result files. Full tables, hour counts, and caveats: [`docs/RESULTS.md`](docs/RESULTS.md). Primary historical window: **2025-11-01 → 2026-10-30**, DE-LU day-ahead, illustrative 1 MW / 2 MWh BESS. Some later experiments on that calendar use **8,736** h rather than **8,735** h and are **not** a re-run of the headline ML path.

| Result | Window | Headline (paper cash) | Source |
| --- | --- | --- | --- |
| **Cost-aware ML vs threshold vs perfect foresight** (sourced fees) | 2025-11-01 → 2026-10-30, **8,735** h | Threshold **32,367** €; cost-aware ML **65,473** € (**79.6%** of cost-aware PF **82,271** €); Δ vs threshold **+90.9 [76.6, 104.7]** €/day | [`sourced_fees_backtest.json`](packages/forecast/results/sourced_fees_backtest.json) |
| **Live pilot accuracy** | **2026-10-28 → 2026-11-10**, 14 d / 336 h (re-run **2026-11-10**) | MAE **39.20** vs naive **75.68** €/MWh; coverage **52.4%**; ML net **3,351** € (**87.0%** of PF net **3,852**) | [`results/live/LIVE_PILOT.md`](results/live/LIVE_PILOT.md) |
| **Bid curves + water value** | Same 12-month calendar, **8,736** h, same-fan climatology (re-run **2026-11-14**) | Lock **60,379** vs quantile **13,082** vs water-value **30,675**. Water-value vs lock **−81.60 [−99.12, −61.52]** €/day (**did not beat** the schedule); vs myopic quantile **+48.33 [39.45, 58.87]** €/day (**improved**). Not comparable to the 65,473 € path | [`GATE_CLOSURE_BIDDING.md`](packages/forecast/results/GATE_CLOSURE_BIDDING.md) |
| **Inter-day water value (48-h horizon)** | Same 12-month calendar, **8,736** h, same climatology fan (run **2026-11-15**) | Baselines reproduced exactly (lock **60,379**, water-value bids **30,675**). 48-h lock **60,349** (**−0.08 [−0.25, 0.00]** €/day); 48-h water-value bids **30,689** (**+0.04 [−1.79, 1.81]**); ORACLE realised D+1 lock **56,613** (**−10.35 [−18.81, −4.24]**). **No gain**: the lock ends every day at the SoC floor either way, so the bid-vs-lock gap is intra-day, not terminal SoC | [`MULTIDAY_WATER_VALUE.md`](packages/forecast/results/MULTIDAY_WATER_VALUE.md) |
| **Degradation-aware dispatch (SoH feedback)** | Same 12-month calendar, **8,736** h, climatology lock, sourced fees (run **2026-11-16**) | LP wear addend swept 0–20 €/MWh/side, each re-run at SoH 1.0/0.9/0.8/0.7; fade calibrated on NREL 15 y at ~1 cycle/day. Addend 5 reproduces the lock (**60,379**). 15-y NPV of market cash: addend 0 **616.2 k€** · physics 1.63 **605.7 k€** · preset 5 **581.8 k€** · 10 **559.2 k€**. Year-1 addend 0 vs 5 **+14.63 [8.05, 22.49]** €/day. No interior optimum; holding ~1 EFC/day needs ~10 €/MWh | [`DEGRADATION_SWEEP.md`](packages/forecast/results/DEGRADATION_SWEEP.md) |
| **Warranty EFC cap (explicit LP constraint)** | Same 12-month calendar, **8,736** h, climatology lock, sourced fees (run **2026-11-17**) | Physics addend 1.63 + a causal 365 EFC/yr budget as a hard daily throughput constraint (≤2 EFC/day, both ASSUMED), SoH fed back as in the sweep. 15-y NPV: addend-10 proxy **559,153** (reproduced) · flat 1 EFC/day cap **554,890** · banked budget **559,215** · banked + adaptive shadow addend ≤5 **568,009** (≤10 556,130; ≤20 554,965) · hindsight constant addend 8.77 563,929. Year-1 daily cash vs proxy: banked **+0.50 [−3.33, 4.57]**, shadow ≤5 **+3.42 [−2.13, 8.39]** €/day. **The cap meets the warranty at the proxy's value; no significant gain** | [`EFC_CAP.md`](packages/forecast/results/EFC_CAP.md) |
| **Warranty budgets out of sample (walk-forward)** | Three DE-LU years 2023-11 → 2026-10 (W1/W2/W3), climatology lock, sourced fees (run **2026-11-20**) | Policy chosen on earlier year(s), scored on the next: W1 → W2, W2 → W3, W1+W2 → W3. A constant addend tuned to 365 EFC does **not** transfer (needs 10.93 / 14.79 / 8.79 €/MWh; carried forward it hits **435** EFC in W2, breaking the warranty, and **280** EFC in W3, −52 k€). The addend-10 proxy breaks the assumed warranty in W1/W2 (408 / 450 EFC). Banked + shadow λ≤5 is picked on every split and is the best compliant policy on every test window (W3 **568,009** €, regret 0), but vs plain bank: **+0.67 [−0.71, 2.08]** and **+2.92 [−2.05, 6.76]** €/day. **Budgets are robust; the shadow edge is not significant** | [`EFC_OOS.md`](packages/forecast/results/EFC_OOS.md) |
| **Warranty contract variants** (v0.10.0) | Same 12-month calendar (15-y lifecycle) + the three years 2023-11 → 2026-10 run back to back, climatology lock, sourced fees, physics addend 1.63 (run **2026-11-21**) | Stylised ASSUMED contract forms. Counting the warranty as **discharged MWh against nameplate** instead of EFC of current usable energy allows 383 vs 364 EFC in year 1 and 535 vs 364 at SoH 0.7: 15-y NPV bank **578,917** vs **559,215** €, shadow 5 **585,650** vs **568,009** € (year-1 +2.25 [1.30, 3.15] / +2.57 [1.36, 4.00] €/day), but SoH falls to 78.3 / 78.6 % by year 15 (below the 80 % EoL). An **annual reset** changes nothing (identical to < 0.01 €/day on the 3-year path): the bank is empty at every anniversary anyway | [`WARRANTY_VARIANTS.md`](packages/forecast/results/WARRANTY_VARIANTS.md) |
| **Warranty budget in the tick simulator** (v0.10.0) | 2025-11-01 → 2026-10-30, hour by hour, gate closure 12:00 D-1, rolling 90-day forecast, 100 warm-up days (run **2026-11-21**) | `gridpilot-sim run --efc-budget bank` (or `shadow`). After three simulator fixes (see CHANGELOG 0.10.0) the simulator matches the batch backtest within 0.3–0.7 % (wear 5, no budget: **69,303** € / 456 EFC vs batch 69,535 € / 458). Bank keeps 362–363 EFC (≤ 365). Shadow 5 on top of the 5 €/MWh preset over-restricts (345 EFC, −4.84 [−8.90, −1.07] €/day vs bank); at the physics addend shadow vs bank +2.75 [−2.13, 6.21] €/day (**not significant**, as in v0.9.0) | [`EFC_BUDGET_SIM.md`](packages/simulator/benchmarks/EFC_BUDGET_SIM.md) |
| **ML forecast in the tick simulator** (v0.12.0) | 2025-11-01 → 2026-10-30, hour by hour, cost-aware LP locked at gate closure 12:00 D-1, all of D-1 visible, 100 warm-up days, sourced fee, wear 5 (run **2026-11-29**) | Published ML ensemble (fundamentals + rolling CQR) inside the simulator: **79,130 €** net after wear and fee (94.8 % of the PF oracle) vs **60,371 €** for rolling 90-day quantiles, **+52.60 [41.45, 64.47] €/day**. It is 13.7 k€ above the batch ML path (65,473 €) because the batch re-solves every hour of D; solved once per day it gives 78,762 €. Fixes: DST delivery days, post-run drawdown flag. Caveat: wind/solar TSO forecasts are due by 18:00 D-1, after the gate (not quantified) | [`ML_FORECAST_SIM.md`](packages/simulator/benchmarks/ML_FORECAST_SIM.md) |
| **Fundamentals vintage test** (v0.13.0) | Same harness as v0.12.0 (run **2026-11-30**); TSO wind/solar forecasts for D replaced by those issued for D-1 (public at the gate), load lagged too, or no fundamentals | **Quantifies the v0.12.0 caveat.** Lagged wind/solar: **74,295 €** (−13.07 [−16.13, −10.23] €/day vs 79,130 €), equal to price-only ML **74,475 €** (−0.28 [−2.77, 2.51]); lagged load as well 72,556 €. The fundamentals gain needs same-day D forecasts; strictly ex-ante ML is **74.3–74.5 k€** (89 % of PF), still +14 k€ over rolling quantiles | [`FUND_VINTAGE_SIM.md`](packages/simulator/benchmarks/FUND_VINTAGE_SIM.md) |
| **Fan calibration vs paper P&L** (v0.14.0) | Same harness, ex-ante `lag1-res` ML fan replayed for every arm (run **2026-12-01**) | Causal online quantile tracking (one update per delivery day) lifts P10–P90 coverage **74.8 % → 79.4 %** (above-P90 misses 14.7 % → 10.2 %; width 75.9 → 91.6 €/MWh). **Paper P&L does not improve**: lock unchanged by construction (74,295 €); quantile bids −0.18 [−1.40, 0.86], water-value bids −1.18 [−3.32, 1.02] €/day (lr 48, pre-declared); larger steps worse. Bids still far below the lock (−116.50 €/day water-value) | [`FAN_CALIBRATION_SIM.md`](packages/simulator/benchmarks/FAN_CALIBRATION_SIM.md) |
| **CVaR on the ML fan's own errors** (v0.15.0) | Same harness; CVaR LP scenarios = P50 + the last 60 public forecast errors (run **2026-12-03**) | Fan-residual scenarios beat raw-history scenarios by **+12.56 / +13.79 €/day** (λ0 / λ2; CIs exclude 0). Risk-neutral λ0 slightly beats the P50 lock (**75,028 vs 74,295 €**, +1.90 [0.47, 4.27] €/day). The pre-declared λ2 arm **loses −10.57 [−12.93, −8.18] €/day**. It cuts loss days 3 → 1 and the worst day −14.4 → −3.1 €, but the worst-5 %-days mean falls (idles 20 days) | [`CVAR_FAN_SIM.md`](packages/simulator/benchmarks/CVAR_FAN_SIM.md) |
| **Fill-learned bid shading** (v0.16.0) | Same harness; the locked P50 schedule bid with fan-scaled limits `P50 ± k·(fan half-width)`, k learned each gate from the last 60 public days' replayed fills (run **2026-12-04**) | **Negative:** every fixed limit loses vs the price-taking lock (k = 2: −5.19 [−8.07, −2.36] €/day; k = 0: −149.6). Day-level forecast errors break charge/discharge pairs. The pre-declared learned arm converges to the lock (k = inf on 241 of 363 days; market cash identical, net 74,305 vs 74,295 €) | [`ANCHORED_BIDS_SIM.md`](packages/simulator/benchmarks/ANCHORED_BIDS_SIM.md) |
| **Spread-aware linked blocks** (v0.17.0) | Same harness; the locked P50 cycle submitted as one SDAC linked block family (parent BUY on the charge hours, child SELL on the discharge hours, fill-or-kill), executed only if its cash covers m × (fee + wear) (run **2026-12-05**) | Pre-declared m = 1: **+0.38 [+0.16, +0.65] €/day** net (74,434 vs 74,295 €). 9 of 362 families rejected, exactly the lock's 9 net-loss days (−139.9 €); every other day is identical. Small: a loss-day filter, and it depends on the ASSUMED wear (market cash −0.17 €/day). m = 2 −0.88, m = 5 −13.2 €/day. Price-taker and no paradoxical rejection ASSUMED; the lock stays default | [`SPREAD_BLOCKS_SIM.md`](packages/simulator/benchmarks/SPREAD_BLOCKS_SIM.md) |
| **Exclusive Links candidate cycles** (v0.18.0) | Same harness; up to six candidate cycles fixed at the 12:00 gate (lock P50, P50 ±1 h, P10, P90, one-EFC cap) submitted as one EPEX Exclusive Links family; the exchange keeps at most one (run **2026-12-06**) | Pre-declared six candidates, m = 1: **78,065 vs 74,295 €, +10.36 [+8.27, +12.83] €/day** net (market cash alone +9.07 €/day); PF capture 89.0 % → 93.5 %; lock kept on 131 of 355 accepted days; 0 net-loss days. Lock only +0.90, ±1 h shifts +5.05 €/day. Price taker / no paradoxical rejection / no SAB fee ASSUMED (they matter more here); lock stays default | [`EXCLUSIVE_LINKS_SIM.md`](packages/simulator/benchmarks/EXCLUSIVE_LINKS_SIM.md) |
| **Price-impact stress test** (v0.19.0) | Same harness; linear own-volume impact k = slope × fleet MW with a PROXY slope of 3.57 €/MWh per GW (within-day DA price vs TSO residual-load forecast, pre-window), Exclusive Links cleared on each alternative's impacted prices (run **2026-12-07**) | Price taker is fine up to about 100 MW (under 1 % of net). At the pre-declared **1 GW** the lock falls 74,295 → **68,009 €** (−8.5 %) and Exclusive Links 78,065 → **72,163 €** (−7.6 %); the Exclusive Links advantage grows to **+11.41 [+8.99, +14.29] €/day** (2 GW: +13.92), because smaller cycles are chosen and more days are rejected. Upper bound: the lock LP ignores its impact, and an impact-aware lock is next | [`PRICE_IMPACT_SIM.md`](packages/simulator/benchmarks/PRICE_IMPACT_SIM.md) |
| **Impact-aware planning** (v0.20.0) | Same harness and PROXY slope; the cost-aware LP plans sum p q - k q^2 (8-segment piecewise-linear) for the lock and every Exclusive Links candidate (run **2026-12-17**) | At the pre-declared **1 GW** the impact-aware lock gains **+1.32 [-0.03, +2.54] EUR/day** (not significant), at 2 GW +6.65 [+4.73, +8.38] by spreading cycles over more hours. Against this fair baseline the Exclusive Links edge is **+9.21 [+7.06, +11.32] EUR/day** at 1 GW (v0.19.0: +11.41) and +7.80 at 2 GW (v0.19.0: +13.92). The edge shrinks with fleet size, it does not grow | [`IMPACT_AWARE_SIM.md`](packages/simulator/benchmarks/IMPACT_AWARE_SIM.md) |
| **Impact slope by residual-load bucket** (v0.21.0) | Same harness, impact-aware planning; own-impact PROXY slope per residual-load-forecast quintile (pre-window), per-hour k_t (run **2026-12-18**) | Bucket slopes 3.14-4.07 EUR/MWh per GW (U-shape, linear 3.57). At the pre-declared **1 GW** the bucket slope costs the lock **-0.27 [-0.44, -0.10] EUR/day**; the Exclusive Links edge stays **+9.08 [+7.02, +11.01] EUR/day** (linear +9.21). Robust to the linear-slope assumption | [`BUCKET_IMPACT_SIM.md`](packages/simulator/benchmarks/BUCKET_IMPACT_SIM.md) |
| **Expanded Exclusive Links candidates** (v0.22.0) | Same harness; 13 candidate generators (2 h shifts, interpolated fan quantiles, volatility-scaled P50, two-EFC cap) vs the v0.18.0 six, deduplicated, <= 24 per family (run **2026-12-19**) | Pre-declared primary (price taker, N = 0): **ext13 - all6 +1.89 EUR/day [95 % CI +1.44, +2.49]** (net 78,752 vs 78,065 EUR per 1 MW unit-year; lock 74,295). ext13 - lock +12.25 [+9.77, +15.59]. At the 1 GW impact-aware fleet (linear slope PROXY): ext13 - all6 **+2.55 [+1.76, +3.67]**, ext13 - lock +11.76 [+9.12, +14.78] (net 72,770 / 71,841 / 68,489). Small but outside zero | [`XLINKS_CANDIDATES_SIM.md`](packages/simulator/benchmarks/XLINKS_CANDIDATES_SIM.md) |
| **Causal candidate pruning** (v0.23.0) | Same harness; cap the Exclusive Links family at six slots and fill five with the ext13 candidates of highest trailing 28-day counterfactual value (shadow clearing after DA publication) (run **2026-12-20**) | Pre-declared primary (price taker, N = 0): **adapt6 - all6 -2.36 EUR/day [95 % CI -4.02, -0.52]** (net 77,205 vs 78,065 EUR per 1 MW unit-year; ext13 78,752; lock 74,295): the causal top-6 rule **loses** to the hand-picked six. adapt6 - ext13 -4.25 [-6.14, -2.45]; adapt6 - lock +8.00 [+6.01, +10.46]. At the 1 GW impact-aware fleet (linear slope PROXY): adapt6 - all6 -1.33 [-2.62, +0.30] (n.s.; net 71,359 vs 71,841). Post-hoc duplicate-aware variant: -0.03 [-0.43, +0.44] (null). Negative result | [`XLINKS_PRUNING_SIM.md`](packages/simulator/benchmarks/XLINKS_PRUNING_SIM.md) |
| **Dropped-child-aware Exclusive Links candidates** (v0.25.0) | Same harness on both windows; opt-in `xlinks_dropped_child_aware` re-optimises a candidate whose plan discharges where its own ex-ante path is below the sell floor, forbidding discharge there (run **2026-12-25**) | Pre-declared primary (previous year, price taker, N = 0): **ext13+aware - ext13 +0.365 EUR/day [95 % CI 0.000, +0.980]** (72,372 vs 72,239); reference-window check +0.518 [+0.008, +1.440] (78,941 vs 78,752). Never worse on a day at N = 0. The 2025-05-10 loss (-87.63) is removed (362.41 -> 450.04). 1 GW: 0.000 and +0.050 [-0.005, +0.129]. Small, flag stays off by default | [`XLINKS_DROPPED_CHILD_SIM.md`](packages/simulator/benchmarks/XLINKS_DROPPED_CHILD_SIM.md) |
| **Previous-year re-test of the candidate menu** (v0.24.0) | Unchanged v0.22.0 menus replayed on the preceding year 2024-11-01 -> 2025-10-30 with ex-ante ML lag1-res fans (run **2026-12-24**) | Pre-declared primary (price taker, N = 0): **ext13 - all6 +1.05 EUR/day [95 % CI +0.46, +1.57]** (net 72,239 vs 71,857; lock 67,930), smaller than the +1.89 of the reference window but still above zero. 1 GW impact-aware: +1.63 [+1.20, +2.17]. One loss day, 2025-05-10 (-87.63 EUR, vol_hi with a dropped sell child); the volatility arm alone is not significant (+0.34 [-0.19, +0.79]) | [`XLINKS_OOS_SIM.md`](packages/simulator/benchmarks/XLINKS_OOS_SIM.md) |
| **Three-year stability of Exclusive Links + dropped-child-aware** (v0.26.0) | Unchanged v0.25.0 arms on three non-overlapping years, adding 2023-11-01 -> 2024-10-30 (W1) to the previous year (W2) and reference window (W3); 1,093 days; ex-ante ML lag1-res fans (run **2026-12-26**) | Pre-declared primary (W1, price taker, N = 0): **ext13+dca - ext13 +0.230 EUR/day [95 % CI +0.000, +0.668]** (54,545 vs 54,461; better on 3 days, worse on 0). Pooled over three years: **+0.371 [+0.067, +0.829]**, never worse on any of 1,093 days; ext13 - all6 pooled **+1.450 [+1.145, +1.761]**. Walk-forward choice picked ext13+dca for both later years (regret 0). 1 GW: +0.024 [+0.003, +0.051]. Small; dca stays off by default | [`XLINKS_MULTIYEAR_SIM.md`](packages/simulator/benchmarks/XLINKS_MULTIYEAR_SIM.md) |
| **Scenario check for sell children dropped despite a forecast above the floor** (v0.27.0) | Same three windows as v0.26.0; opt-in `xlinks_scenario_drop_threshold` also forbids discharge in candidate hours whose fan-residual scenario probability of a price below the sell floor is >= threshold (run **2026-12-27**) | Pre-declared primary (W1, price taker, N = 0): **ext13+sdp50 - ext13+dca 0.000 EUR/day [0.000, 0.000]**; identical on all 1,093 days, also at 1 GW. Threshold 0.3 pooled +0.001. Negative result; stays off. 2024-10-17 loss of ext13 vs all6 explained as a calendar-day boundary effect (both chose p90) | [`XLINKS_SCENARIO_DROP_SIM.md`](packages/simulator/benchmarks/XLINKS_SCENARIO_DROP_SIM.md) |
| **Joint price-and-impact scenario LP** (v0.28.0) | Two windows, 726 days; 20 causal scenarios pairing ML forecast errors with daily impact-slope PROXY; optional standalone module (run **2026-12-29**) | Pre-declared primary (W2, 1 GW): **joint CVaR − P50 fixed impact −7.32 EUR/day [90 % CI −9.86, −4.27]**. Secondary: risk-neutral scenario LP gains +3.53 [+1.63, +6.13] EUR/day. Defaults unchanged | [`SCENARIO_IMPACT_SIM.md`](packages/simulator/benchmarks/SCENARIO_IMPACT_SIM.md) |
| **Risk-neutral scenario LP ablation** (v0.29.0) | Same 726 days; separates the hourly forecast-bias correction from the recent impact slope (5 deterministic arms; run **2026-12-31**) | Pre-declared primary (W2, 1 GW): **P50 + hourly bias − P50 +3.47 EUR/day [90 % CI +1.56, +6.09]**; recent slope alone −0.20 [−0.49, +0.04] and nothing on top of the bias (+0.06 [−0.14, +0.23]); level-only bias ≈ 0. The correction restores the P50's too-flat daily spread (104 → 128 vs actual 132 EUR/MWh) although MAE rises 23.0 → 24.3. Defaults unchanged | [`SCENARIO_ABLATION_SIM.md`](packages/simulator/benchmarks/SCENARIO_ABLATION_SIM.md) |
| **Forecast correction in the main simulator** (v0.30.0) | Optional causal correction from the previous 60 days; lock LP and Exclusive Links, three windows, 1,093 days (run **2027-01-01**) | Pre-declared primary (W1, lock): +1.60 EUR/day [95 % CI −0.18, +3.23]. Pooled: lock **+2.06 [+0.99, +3.20]**, Exclusive Links **+1.04 [+0.06, +2.23]**. Opt-in; defaults unchanged | [`FORECAST_CORRECTION_SIM.md`](packages/simulator/benchmarks/FORECAST_CORRECTION_SIM.md) |
| **Lifecycle asset value** (v0.11.0) | Re-valuation of the stored 12-month SoH re-runs (v0.7.0 sweep, v0.10.0 Part A), 15 y, 7 % real (run **2026-11-23**) | Terminal SoH credit/charge at the cabinet cost (`marginal`, consistent with the physics addend), a strict remaining-life stress test, and augmentation back to the 80 % EoL. Market-only NPVs reproduced exactly. Addend 0 still beats the preset 5 (+28.4 k€ vs +34.4 k€ market-only); only the remaining-life stress test moves the optimum (to 1.63, flat 0–1.63). Nameplate-basis gain shrinks from +19.7 to **+17.4 k€** (bank; remaining life +8.3 k€) but stays positive | [`ASSET_VALUE.md`](packages/forecast/results/ASSET_VALUE.md) |
| **Intraday / imbalance — proxy-only** | Same climatology DA lock | Full ID close **83,394** € (**+23,015**; **+63.23 [52.36, 73.28]** €/day) under **PROXY_ID_EQ_DA**. No public ID or official reBAP series | [`INTRADAY_IMBALANCE.md`](packages/forecast/results/INTRADAY_IMBALANCE.md) |
| **CVaR frontier** | Same calendar, **8,736** h, last 60 causal paths | λ = 0: **69,622** / CVaR **18.56**; λ = 2: **66,718** / **6.34**; **λ = 5 did not beat λ = 2** (CVaR **6.68**). Not a re-run of 65,473 € | [`CVAR_FRONTIER.md`](packages/forecast/results/CVAR_FRONTIER.md) |

On the same 8,735 h window, tight Mondrian lifted 80% coverage to **78.9%** (still short of 80%) but did **not** raise cost-aware ML cash versus rolling CQR (sourced: **65,312** vs **65,473** €). Cost-aware ML paid **€8,219** degradation versus **€25** fees under the sourced preset.

Equity and coverage plots: [`packages/backtest/figures/equity_curve_net.png`](packages/backtest/figures/equity_curve_net.png), [`packages/backtest/figures/coverage_calibration.png`](packages/backtest/figures/coverage_calibration.png).

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,ui]"
pytest -q
```

Paper simulator (synthetic demo, seed 0; not the 12-month backtest):

```bash
gridpilot-sim run --scenario normal --speed 0 --seed 0
gridpilot-sim dashboard
# or
./packages/simulator/scripts/quickstart.sh
```

Policies on the simulator include `--policy cost_aware` (default), `quantile_bids`, `cvar`, and `id_reopt`. See [`docs/SIMULATOR.md`](docs/SIMULATOR.md).

Docker (paper simulator + dashboard on port 8502):

```bash
docker build -t gridpilot-sim -f packages/simulator/Dockerfile .
docker run --rm -p 8502:8502 gridpilot-sim
```

Other CLIs after the same install: `gridpilot-backtest`, `gridpilot-live-pilot` (or `python packages/live/scripts/run_live_pilot.py`). Heavy 12-month walk-forwards are optional; prefer the committed files linked above when you only need the published numbers.

## Data sources and licences

- **Prices and day-ahead load / solar / wind forecasts:** [Energy-Charts](https://www.energy-charts.info/) / SMARD (Bundesnetzagentur, published via Fraunhofer ISE). Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Always attribute.
- **Optional ENTSO-E:** `EntsoeAdapter` reads `ENTSOE_API_TOKEN` from the environment only. Never commit a token.
- **Code and documentation:** MIT (see [`LICENSE`](LICENSE)). Upstream market data keep their own licences.

## Sourced fee table (retrieval 2026-11-10, Asia/Karachi)

Default paper preset: `get_cost_preset("sourced")`. Full citations and items that were **not found**: [`docs/fees.md`](docs/fees.md).

| Item | Status | Figure | Source (retrieved 2026-11-10) |
| --- | --- | --- | --- |
| ECC Lux DA spot **clearing** | Sourced | **0.015 €/MWh** | [ECC Price List 085b, 2 Nov 2026](https://www.ecc.de/fileadmin/ECC/Downloads/About_ECC_AG/Rules/Price_List/Current_Price_List/20261102_ECC_Price_List_085b.pdf) §4.1 |
| DA slippage | Sourced (market design) | **0 €/MWh** | SDAC single clearing price per MTU |
| Battery degradation | **ASSUMED** | **5 €/MWh** throughput | No public €/MWh wear tariff; see fees.md |
| EPEX SPOT DA **trading** fee | **Not found** in current public docs | omitted (lower bound) | [EPEX Fees](https://www.epexspot.com/en/fees), [Price List Guide](https://www.epexspot.com/sites/default/files/download_center_files/New%20Price%20List%20Guide.pdf) |
| ECC ID / SIDC IDA clearing | Sourced, used in the ID layer only | 0.035 €/MWh | Same ECC 085b §4.1 |
| Grid access on stored energy | Sourced, conditional | **0 €/MWh** if eligible | [EnWG § 118(6)](https://www.gesetze-im-internet.de/enwg_2005/__118.html) |
| Official reBAP | Not applied | no series in the published runs | Netztransparenz OAuth; not fetchable |
| Nord Pool DA trading + clearing | Sourced **comparator only** (not in the preset) | 0.055 €/MWh | [Nord Pool Fee Schedule 2026](https://www.nordpoolgroup.com/4a7ad8/globalassets/trading-and-services/nord-pool-fee-schedule-2026-nordic-and-baltic-market.pdf) (Nordic/Baltic PDF; not used as EPEX DE-LU) |

The sourced variable fee is **ECC clearing only**. Real all-in exchange costs may be higher once a current EPEX trading fee and annual membership are included. This is not a quote from EPEX, ECC, or a TSO.

## Limitations and roadmap

**Limitations** (see also [`docs/limitations.md`](docs/limitations.md)):

- Paper trading only — no exchange connectivity, no real orders, no real-money claims.
- Nominal 80% forecast coverage is still **below 80%** in the published batch runs (tight Mondrian **78.9%** on the 12-month window; live pilot **52.4%**). In the simulator, causal quantile tracking (v0.14.0) reaches **79.4%** on the ex-ante ML fan, but it does **not** raise paper profit.
- **No public intraday or official reBAP data** in the published runs; the ID result is **proxy-only**.
- Published runs keep the **ASSUMED 5 €/MWh** wear addend. The 2026-11-16 SoH-feedback sweep ([`docs/DEGRADATION.md`](docs/DEGRADATION.md)) finds it too conservative (NPV −5.9 % vs addend 0, −4.0 % vs the NREL-derived physics value 1.63 €/MWh). The 2026-11-17 run ([`docs/DEGRADATION.md`](docs/DEGRADATION.md#warranty-efc-cap-as-an-lp-constraint-2026-11-17-v080)) models the warranty cap explicitly: physics addend + a banked 365 EFC/yr budget matches the addend-10 proxy's NPV (559.2 k€ both) and uses the budget exactly, but no capped variant beats the proxy with a CI that excludes 0. The 365 EFC/yr and ≤2 EFC/day warranty terms are ASSUMED, not from a real warranty. A 2026-11-20 walk-forward over three years confirms that budgets meet the warranty out of sample and that a tuned single addend does not (435 / 280 EFC on test years), but the shadow λ≤5 edge over the plain bank remains insignificant.
- Gate-closure bid curves still lose to the locked schedule after water-value reservations (**30,675** vs **60,379** €; **−81.60 [−99.12, −61.52]** €/day). They do beat myopic quantile bids (**+48.33 [39.45, 58.87]** €/day). Both CIs exclude 0.
- An inter-day (48-h) water value did **not** help: 48-h lock −0.08 [−0.25, 0.00] €/day, 48-h water-value bids +0.04 [−1.79, 1.81] €/day vs their 24-h versions. Even realised D+1 prices (ORACLE) did not help the lock (−10.35 [−18.81, −4.24] €/day).
- Sourced DA fee omits the unpublished current EPEX trading fee (lower bound).
- Bid-curve, ID, and CVaR cash are not substitutes for the published cost-aware ML **65,473 €** path.
- On the CVaR frontier, **λ = 5 did not** improve out-of-sample CVaR versus λ = 2. In the simulator (v0.15.0), the pre-declared CVaR λ2 on fan-residual scenarios loses −10.57 €/day versus the lock. It mostly avoids losses by idling, and its worst-5 %-days mean is lower than the lock's.

**Roadmap** (honest, not a promise):

- [ ] Public ID-index or official reBAP series, if and when they can be fetched without inventing a proxy.
- [x] Calibration that reaches ~80% coverage, checked against paper profit (**2026-12-01**, v0.14.0): `gridpilot_forecast.fan_calibration` (online conformal quantile tracking, one update per delivery day), `gridpilot-sim run --fan-calibration quantile_tracking`. Coverage 74.8 % → 79.4 %; lock unchanged by construction; quantile / water-value bids −0.18 / −1.18 €/day (CIs include 0). Decision: calibration is useful for honest risk bands, not for profit; default stays `none`.
- [x] Inter-day terminal-SoC / 48-h water value tested (**2026-11-15**): no gain for the lock or the bids. Decision: the price-taking cost-aware **lock stays the default DA policy**. Bid curves remain a research path (water-value reservations 30,675 € vs lock 60,379 €).
- [x] Degradation-aware dispatch with SoH feedback (**2026-11-16**): physics wear value 1.63 €/MWh/side from NREL 2025 cabinet cost + 15-y life (fade split ASSUMED). Lower addends win on NPV, and the preset stays 5 for comparability.
- [x] Explicit warranty EFC cap in the cost-aware LP (**2026-11-17**, v0.8.0): `max_throughput_mwh` + causal `EfcBudget` (flat / bank / shadow). Meets 365 EFC/yr at the addend-10 proxy's NPV (banked 559,215 vs 559,153 €); adaptive shadow ≤5 568,009 € but its CI includes 0. Preset stays 5.
- [x] Walk-forward test of the warranty budgets over three years (**2026-11-20**, v0.9.0): `policy_selection.py`. Tuned constant addends do not transfer (435 / 280 EFC on test years); shadow λ≤5 chosen out of sample on every split, regret 0, but its edge over the plain bank is not significant.
- [x] Warranty contract variants + budget wired into the simulator (**2026-11-21**, v0.10.0): nameplate-discharge basis and annual reset (`EfcBudget(basis=..., reset=...)`, `lp_caps`, `max_discharge_mwh`); `gridpilot-sim run --efc-budget bank|shadow`. The contract basis is worth more than the allocation rule (+17.6–19.7 k€ NPV vs +8.8 k€), and the annual reset is worth nothing here. The simulator fixes (afternoon trading, projected SoC, netting) bring it within 0.3–0.7 % of the batch backtest.
- [x] Lifecycle asset value (**2026-11-23**, v0.11.0): `asset_value.lifecycle_asset` with a terminal SoH credit/charge, a remaining-life stress test and augmentation to EoL. No published decision reverses; the nameplate-basis gain is overstated by 12–58 % but stays positive.
- [x] ML forecaster inside the tick simulator (**2026-11-29**, v0.12.0): `gate_forecast.MLGateForecaster`, `--forecast ml --info-set published`. 79,130 € net vs 60,371 € (rolling 90), +52.6 €/day; explains the gap to the batch path (hourly re-solve, 78,762 € when solved once per day). DST and drawdown-flag fixes.
- [x] Fundamentals publication-time test (**2026-11-30**, v0.13.0): `gate_forecast.lag_fundamentals`, `--fundamentals-vintage latest|lag1-res|lag1-all|none`. Lagged wind/solar 74,295 € = price-only 74,475 € vs 79,130 € latest; strictly ex-ante ML ≈ 74.4 k€.
- [x] Fill-learned shading of schedule-anchored bids (**2026-12-04**, v0.16.0): `gridpilot_forecast.fill_learning`, `gridpilot-sim run --policy anchored_bids --anchored-shade learned`. Negative result: fixed limits lose (k = 2: −5.19 €/day), and the causal learner converges to the price-taking lock (tie). The next placement idea is spread-aware (block / linked orders).
- [x] Spread-aware placement with SDAC linked blocks (**2026-12-05**, v0.17.0): `gridpilot_forecast.block_orders`, `gridpilot-sim run --policy spread_blocks --spread-margin 1`. The whole locked cycle executes only if it covers its own fee + wear: +0.38 €/day (CI excludes 0, but it is only the 9 avoided loss days). It depends on the ASSUMED wear. The lock stays the default.
- [x] Exclusive Links candidate cycles (**2026-12-06**, v0.18.0): `gridpilot_forecast.exclusive_links`, `gridpilot-sim run --policy exclusive_links --spread-margin 1`. The exchange picks the best of up to six gate-time candidate cycles: +10.36 €/day on the ex-ante ML harness (the best paper result so far), under price-taking / no-PRB assumptions and an SAB portfolio. The lock stays the default.
- [x] CVaR LP on the ML fan's own errors (**2026-12-03**, v0.15.0): `cvar_lp.fan_residual_scenarios`, `gridpilot-sim run --policy cvar --cvar-scenarios fan_residual`. It beats history scenarios by about 13 €/day. λ0 is +1.90 €/day over the lock; the pre-declared λ2 is −10.57 €/day (negative). The ID re-opt layer is not stacked, because the ID = DA proxy would overwrite the lock. The lock stays the default.
- [x] Price-impact stress test (**2026-12-07**, v0.19.0): `gridpilot_forecast.price_impact`, `gridpilot-sim run --price-impact K`. The price-taker assumption holds to about 100 MW. At 1 GW the lock loses 8.5 % and Exclusive Links 7.6 %, and the Exclusive Links advantage grows (+11.41 €/day). Next: an impact-aware lock LP (quadratic own-impact term) as the fair baseline.
- [x] Impact-aware planning (**2026-12-17**, v0.20.0): `solve_day_lp_with_costs(impact_eur_mwh_per_mw=k)`, `gridpilot-sim run --price-impact K --impact-aware-planning`. A fair lock baseline under own impact: +1.32 EUR/day at 1 GW (n.s.), +6.65 at 2 GW. The Exclusive Links edge is +9.21 EUR/day at 1 GW and shrinks with fleet size. Next: impact with forecast error (scenario LP), more candidate generators, or a real as-of-12:00 vintage of TSO forecasts.
- [x] Calibrated non-linear impact (**2026-12-18**, v0.21.0): slope by residual-load-forecast quintile, `SimConfig.price_impact_series`. At 1 GW the bucket slope costs the lock -0.27 EUR/day; the Exclusive Links edge is +9.08 EUR/day. Next: impact with forecast error (scenario LP), more candidate generators, or a real as-of-12:00 vintage of TSO forecasts.
- [x] More Exclusive Links candidate generators (**2026-12-19**, v0.22.0): presets `shift` / `quantile` / `vol` / `ext13`; ext13 beats all6 by +1.89 EUR/day as price taker and +2.55 EUR/day at 1 GW. Next: impact with forecast error (scenario LP) or a real as-of-12:00 vintage of TSO forecasts.
- [x] Causal candidate pruning (**2026-12-20**, v0.23.0): `SimConfig.xlinks_prune_top_m`; a six-slot family chosen by trailing counterfactual value loses to all6 (-2.36 EUR/day) and the duplicate-aware variant is only level with it: the ext13 gain needs the extra slots. Next: impact with forecast error (scenario LP) or a real as-of-12:00 vintage of TSO forecasts.
- [x] Previous-year re-test of the Exclusive Links candidate menu (**2026-12-24**, v0.24.0): ext13 - all6 +1.05 [+0.46, +1.57] EUR/day as price taker, +1.63 [+1.20, +2.17] at 1 GW; the gain repeats but is smaller, with one loss day (2025-05-10). Next: impact with forecast error (scenario LP), a dropped-child-aware candidate value, or a real as-of-12:00 vintage of TSO forecasts.
- [x] Dropped-child-aware Exclusive Links candidates (**2026-12-25**, v0.25.0): opt-in `SimConfig.xlinks_dropped_child_aware` / `--xlinks-dropped-child-aware`. ext13+aware - ext13 +0.365 [0.000, +0.980] EUR/day on the previous year and +0.518 [+0.008, +1.440] on the reference window as price taker; the 2025-05-10 failure is removed; nil at 1 GW. Default off. Next: scenario-LP impact with forecast error, a real as-of-12:00 vintage of TSO forecasts, or a dropped-child rule that also covers children whose forecast was above the floor.
- [x] Three-year stability of Exclusive Links + dropped-child-aware candidates (**2026-12-26**, v0.26.0): on the new earlier year 2023-11 -> 2024-10, ext13+dca - ext13 +0.230 [+0.000, +0.668] EUR/day as price taker; pooled over three years +0.371 [+0.067, +0.829], never worse on a day; ext13 - all6 pooled +1.450 [+1.145, +1.761]; walk-forward selection picked ext13+dca twice with regret 0; near zero at 1 GW. dca stays opt-in, default off.
- [x] Scenario check for sell children dropped despite a forecast above the floor (**2026-12-27**, v0.27.0): opt-in `SimConfig.xlinks_scenario_drop_threshold` / `--xlinks-scenario-drop-threshold`. ext13+sdp50 - ext13+dca 0.000 [0.000, 0.000] EUR/day on all three windows as price taker and at 1 GW; negative result, stays off. The 2024-10-17 ext13 loss vs all6 is a day-boundary effect: both menus chose p90 that day.
- [x] Joint price-and-impact scenario LP (**2026-12-29**, v0.28.0): risk-averse joint LP loses to the P50 impact-aware baseline; risk-neutral scenario correction improves net. Defaults unchanged.
- [x] Risk-neutral scenario LP ablation (**2026-12-31**, v0.29.0): the whole gain is the causal hourly bias (shape) correction of the ML P50; the recent impact slope adds nothing. Defaults unchanged.
- [x] Forecast correction in the main simulator (**2027-01-01**, v0.30.0): opt-in hourly, shape-only or level-only correction before planning ([docs](docs/FORECAST_CORRECTION.md)). Positive pooled result over three years; defaults unchanged.
- [ ] Vintage (as-of-12:00) TSO wind/solar forecasts, to measure how much of the ML edge depends on revisions published after gate closure.
- [ ] Current EPEX DE-LU trading fee, if it is published.
- [x] Umbrella monorepo, core runtime, data, forecast, risk, strategies, backtest, dashboard, live paper pilot, simulator.
- [x] Cost-aware LP, sourced fee catalog, gate-closure bids (negative vs lock; water-value layer **2026-11-14**), ID proxies, CVaR frontier, simulator hooks.

## Further documentation

| Page | Contents |
| --- | --- |
| [`docs/index.md`](docs/index.md) | Full docs index |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Data flow and key classes |
| [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | Forecast, LPs, SDAC timing, bootstrap CIs |
| [`docs/RESULTS.md`](docs/RESULTS.md) | Complete result tables and source files |
| [`docs/fees.md`](docs/fees.md) | Sourced vs assumed costs |
| [`docs/BIDDING.md`](docs/BIDDING.md) · [`docs/INTRADAY.md`](docs/INTRADAY.md) · [`docs/CVAR.md`](docs/CVAR.md) · [`docs/SIMULATOR.md`](docs/SIMULATOR.md) | Design notes |
| [`docs/GLOSSARY.md`](docs/GLOSSARY.md) · [`docs/FAQ.md`](docs/FAQ.md) | Terms and short answers |
| [`CHANGELOG.md`](CHANGELOG.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) | History and how to help |

## Licence

MIT for code and documentation. Energy-Charts / SMARD data remain [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) — always attribute.

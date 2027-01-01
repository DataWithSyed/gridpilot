# Results

All figures below were produced by scripts in this repository and are copied from committed result files or the README entries that those files support. Nothing here is a new run. **Paper trading only — not real-money performance.**

Primary historical window unless noted: **2025-11-01 → 2026-10-30**, DE-LU day-ahead, Energy-Charts CC BY 4.0, illustrative **1 MW / 2 MWh** BESS. Some tables use **8,735** hours and some later same-window experiments use **8,736** hours (364 days; spring/fall DST cancel). The one-hour difference is labelled per table and the series are not mixed when comparing policies.

## 1. Market snapshot (12-month window)

Source: README / fundamentals + CQR backtest (`packages/forecast/results/long_window_eval.json`, `packages/forecast/results/costs_mondrian_equity.json`).

| Metric | Value |
| --- | --- |
| Hours / DA mean | **8,735** h · **110.88** €/MWh (min −499 · max 697.31 · **5.17%** negative) |
| Forecast MAE | Ensemble + fundamentals **16.26** vs naive **33.98** €/MWh |
| 80% coverage | Raw **50.0%** → rolling CQR **72.2%** → Mondrian CQR **78.2%** (nominal 80%; still short) |
| Reliability (Mondrian) | P10 **8.2%** · P50 **46.5%** · P90 **86.4%** (rolling CQR was 8.8 / 40.7 / 81.0) |

## 2. Accounting-only net of assumed costs (fee 0.05 / slip 0.50 / deg 5)

Strategies are **not** re-optimised for fees in this table. Source: `packages/forecast/results/costs_mondrian_equity.json` and the README entry dated 2026-11-10.

| Strategy (net of base costs) | Final cash € | Capture of PF | Daily PnL P10 / P50 / P90 € | CVaR₅% loss € | Max DD € | Δ€/day vs thr. (90% CI) |
|---|---:|---:|---|---:|---:|---|
| Threshold | 31,944 | 44.2% | −61.74 / 76.78 / 247.22 | 175.43 | 309 | — |
| ForecastDrivenLP (climatology) | 33,932 | 47.0% | −54.25 / 51.62 / 300.21 | 178.83 | 434 | +5.5 [−5.5, 15.9] *(CI crosses 0)* |
| RiskAwareForecastLP (climatology) | 26,860 | 37.2% | −5.59 / 26.01 / 238.50 | 114.29 | 455 | −14.0 [−25.0, −4.5] |
| **MLForecastDrivenLP** (fund+rolling CQR) | **57,153** | **79.2%** | 0.00 / 135.30 / 362.07 | 79.79 | 466 | **+69.3 [53.3, 82.1]** |
| ML MondrianForecastDrivenLP | 55,501 | 76.9% | −5.48 / 125.88 / 363.69 | 81.99 | 460 | +64.7 [49.2, 79.0] |
| MLRiskAwareForecastLP | 45,566 | 63.1% | 0.00 / 93.47 / 292.63 | **43.06** | 455 | +37.4 [25.1, 48.1] |
| Perfect foresight (oracle) | 72,192 | 100% | 26.91 / 177.22 / 396.57 | 9.23 | 495 | +110.6 [91.7, 124.9] |

**Gross (zero fee/slip/deg):** threshold **36,334** € · ML **68,822** € · Mondrian-ML **67,508** € · PF **85,231** €.

**Cost sensitivity (ML vs threshold final cash €):**

| Scenario | fee / slip / deg | Threshold | ML | ML / thr |
|---|---|---:|---:|---:|
| zero | 0 / 0 / 0 | 36,334 | 68,822 | **1.89×** |
| fee_deg | 0.05 / 0 / 5 | 32,340 | 58,204 | **1.80×** |
| **base** | **0.05 / 0.50 / 5** | **31,944** | **57,153** | **1.79×** |
| stress | 0.10 / 1.0 / 10 | 27,555 | 45,483 | **1.65×** |

Figures: [`packages/backtest/figures/equity_curve_net.png`](../packages/backtest/figures/equity_curve_net.png), [`packages/backtest/figures/coverage_calibration.png`](../packages/backtest/figures/coverage_calibration.png).

Mondrian improved coverage (72.2 → 78.2%) but Mondrian-calibrated ML cash was slightly **below** rolling-CQR ML (55,501 vs 57,153). Calibration quality ≠ automatic PnL gain.

## 3. Cost-aware LP + tight Mondrian (assumed costs, same window)

Source: `packages/forecast/results/cost_aware_tight_mondrian.json` (assumed-cost re-run, 2026-11-10). Coverage on this re-run: raw 50.0% → rolling 72.2% → residual-load Mondrian 76.6% (this re-run) / 78.2% (prior published) → **tight Mondrian 78.9%**. Tight-CQR P50 MAE **16.07** vs rolling **16.26** vs naive **33.98** €/MWh. Reliability (tight Mondrian): P10 **7.8%** · P50 **46.8%** · P90 **86.8%**.

| Strategy (net of base costs) | Final cash € | Capture of cost-aware PF | Throughput MWh | CVaR₅% loss € | Δ€/day vs threshold (90% CI) | Δ€/day vs non-reopt ML (90% CI) |
|---|---:|---:|---:|---:|---|---|
| Threshold (unchanged path) | 31,944 | 39.3% | 791 | 175.43 | — | −69.3 [−82.1, −53.3] |
| ML, accounting-only (not re-optimised) | 57,153 | 70.3% | 2,103 | 79.79 | +69.3 [53.3, 82.1] | — |
| **ML cost-aware LP** (rolling CQR) | **64,646** | **79.5%** | 1,612 | **11.11** | **+89.8 [75.5, 103.7]** | **+20.6 [14.6, 27.6]** |
| ML cost-aware + tight Mondrian | 64,487 | 79.3% | 1,680 | 30.87 | +89.4 [75.5, 103.7] | +20.1 [14.1, 27.8] |
| PF, accounting-only | 72,192 | 88.8% | 2,349 | 9.23 | +110.6 [91.7, 124.9] | +41.3 [33.7, 47.3] |
| **Cost-aware PF** (oracle) | **81,314** | **100%** | 1,947 | — | +135.6 [117.6, 151.0] | +66.4 [57.4, 74.6] |

Re-optimising for costs **improved** net cash (57,153 → 64,646; +20.6 €/day, CI excludes 0). Tight Mondrian **improved coverage** but **did not improve P&L** versus rolling cost-aware ML (64,487 vs 64,646).

## 4. Sourced fee preset (headline 12-month comparison)

Retrieval 2026-11-10. Source: [`docs/fees.md`](fees.md), `packages/forecast/results/sourced_fees_backtest.json`. Window **8,735** h. Cost-aware strategies re-run under sourced costs (fee 0.015 / slip 0 / deg still ASSUMED 5).

| Strategy (net of sourced costs) | Final cash € | Capture of cost-aware PF | Throughput MWh | CVaR₅% loss € | Δ€/day vs threshold (90% CI) | Δ€/day vs non-reopt ML (90% CI) |
|---|---:|---:|---:|---:|---|---|
| Threshold (unchanged path) | 32,367 | 39.3% | 791 | 174.25 | — | −71.2 [−84.0, −55.3] |
| ML, accounting-only (not re-optimised) | 58,277 | 70.8% | 2,103 | 75.88 | +71.2 [55.3, 84.0] | — |
| **ML cost-aware LP** (rolling CQR) | **65,473** | **79.6%** | 1,644 | **13.07** | **+90.9 [76.6, 104.7]** | **+19.8 [13.8, 26.7]** |
| ML cost-aware + tight Mondrian | 65,312 | 79.4% | 1,706 | 28.75 | +90.5 [76.5, 104.6] | +19.3 [13.3, 26.7] |
| PF, accounting-only | 73,449 | 89.3% | 2,349 | 5.48 | +112.9 [93.9, 127.1] | +41.7 [34.1, 47.6] |
| **Cost-aware PF** (oracle) | **82,271** | **100%** | 1,972 | — | +137.1 [119.0, 152.7] | +65.9 [57.0, 73.9] |

Cost-aware ML paid **€8,219** degradation vs **€25** fees under this preset. This is the headline “cost-aware ML vs threshold vs perfect foresight” comparison.

## 5. Gate-closure bid curves (and water-value layer)

Source: [`packages/forecast/results/GATE_CLOSURE_BIDDING.md`](../packages/forecast/results/GATE_CLOSURE_BIDDING.md), `packages/forecast/results/gate_closure_bidding.json`. Window **8,736** h, 364 days, sourced fees. Same-fan comparison only. The climatology lock / quantile / anchored cash is unchanged from the 2026-11-10 run; water-value curves were added in a **2026-11-14** re-run of the same climatology script. The ML schedule row is **price-only and unclipped** (479.4 cycles), was **not** re-run on 2026-11-14, and is **not** a re-run of the 65,473 EUR path (411 cycles, fundamentals + PaperAgent clips).

| Forecast | Locked schedule € | Quantile bids € | Anchored bids € | Water-value bids € | vs schedule €/day (90% CI) |
|---|---:|---:|---:|---:|---|
| 90-day hour-of-day climatology (2026-11-14) | 60,379 | 13,082 | 17,740 | **30,675** | quantile **−129.94 [−149.98, −107.28]**; anchored **−117.14 [−139.04, −94.56]**; water-value **−81.60 [−99.12, −61.52]** |
| Walk-forward ML + tight Mondrian (price-only, 2026-11-10) | 75,102 | 3,566 | 22,867 | — | quantile **−196.53 [−222.03, −171.41]**; anchored **−143.50 [−163.33, −122.56]** |

Climatology cycles: lock **457.8**, quantile **150.7**, anchored **75.4**, water-value **212.0**.

**Water-value vs the locked schedule: did not improve** (CI excludes 0). **Water-value vs myopic quantile bids: improved** by **+17,594** €, **+48.33 [39.45, 58.87]** €/day (CI excludes 0). Reservations reduce under-cycling relative to the myopic fan (151 → 212 cycles) but still trail the price-taking lock (458 cycles). Design: [BIDDING.md](BIDDING.md).

### 5b. Inter-day water value: 48-h receding horizon (2026-11-15)

Source: [`packages/forecast/results/MULTIDAY_WATER_VALUE.md`](../packages/forecast/results/MULTIDAY_WATER_VALUE.md), `multiday_water_value.json`, script `packages/forecast/scripts/run_multiday_water_value.py`. Same climatology fan, window (8,736 h, 364 days) and sourced fees as section 5. The D+1 path is the same causal climatology P50 on D+1's hours, so it is known at the 12:00 D-1 gate closure. Each policy keeps its own SoC.

| Policy | Paper cash € | Cycles | Δ€/day vs 24-h version (90% CI) |
|---|---:|---:|---|
| Locked schedule, 24-h LP (published) | 60,379 | 457.8 | — |
| Locked schedule, day D of a 48-h LP | 60,349 | 457.8 | −0.08 [−0.25, 0.00] |
| ORACLE: 48-h LP with **realised** D+1 prices | 56,613 | 471.1 | −10.35 [−18.81, −4.24] |
| Water-value bids, 24-h water values (published) | 30,675 | 212.0 | — |
| Water-value bids, 48-h water values | 30,689 | 177.5 | +0.04 [−1.79, 1.81] |
| ORACLE: water-value bids, realised D+1 path | 31,298 | 191.9 | +1.71 [−0.56, 3.84] |

**Did not improve.** The 24-h baselines reproduce section 5 to the euro. A 48-h horizon raises the mean last-hour water value from 0 to **112.98 €/MWh**, but the 48-h lock still ends **every** day at the SoC floor (0.0 % of days above it). Refilling in the cheap D+1 night beats carrying energy across midnight for a 1 MW / 2 MWh battery on DE-LU prices. The 48-h bids trade fewer cycles (178 vs 212) for the same cash. Realised D+1 prices (ORACLE) do not help the lock either: day D is still planned on P50, and the next day's lock no longer knows why energy was carried. The remaining bid-vs-lock gap (−81.6 €/day) is therefore an **intra-day bid-placement** problem, not a terminal-SoC problem. Decision: the price-taking lock stays the default DA policy. Not comparable to the 65,473 € ML path.

### 5c. Degradation-aware dispatch with SoH feedback (2026-11-16)

Source: [`packages/forecast/results/DEGRADATION_SWEEP.md`](../packages/forecast/results/DEGRADATION_SWEEP.md), `degradation_sweep.json`, script `packages/forecast/scripts/run_degradation_sweep.py`; method in [`docs/DEGRADATION.md`](DEGRADATION.md). Same climatology lock, window and sourced fee as section 5. The LP wear addend is swept, and each value is re-run at SoH 1.0 / 0.9 / 0.8 / 0.7. A fade model calibrated on NREL's 15-year / ~1 cycle-per-day lifetime (50/50 cycle/calendar split ASSUMED) carries SoH across a 15-year horizon (7 % real, price year repeated, no augmentation). Market cash excludes wear, which appears as lost capacity. Addend 5 reproduces the published lock (60,379 €) exactly.

| Addend (€/MWh/side) | Year-1 market cash (€) | Year-1 EFC | SoH after 15 y | 15-y NPV (€) |
|---|---:|---:|---:|---:|
| 0 | 74,862 | 627 | 72.7 % | **616,202** |
| 1.63 (NREL-derived physics value) | 73,051 | 561 | 74.5 % | 605,679 |
| 5 (published preset) | 69,535 | 458 | 77.4 % | 581,768 |
| 10 | 66,015 | 346 | 80.5 % | 559,153 |
| 20 | 54,436 | 212 | 84.2 % | 467,459 |

**The preset is too conservative.** NPV falls monotonically with the addend at cycle shares of 25 %, 50 % and 75 %. Year-1 daily cash, addend 0 vs 5: **+14.63 [8.05, 22.49]** €/day. Addend 1.63 vs 5: **+9.66 [4.26, 15.31]**. There is no interior optimum under linear fade. The practical limit is a warranty throughput cap: about 1 EFC/day needs an addend of ~10 €/MWh (−57.0 k€ NPV vs addend 0). Published figures keep the 5 €/MWh preset for comparability. Not comparable to the 65,473 € ML path.

### 5d. Warranty EFC cap as an explicit LP constraint (2026-11-17, v0.8.0)

Source: [`packages/forecast/results/EFC_CAP.md`](../packages/forecast/results/EFC_CAP.md), `efc_cap.json`, `efc_cap.png`, script `packages/forecast/scripts/run_efc_cap.py`; method in [`docs/DEGRADATION.md`](DEGRADATION.md). Same lock, window (364 days, 8,736 h), sourced fee, SoH re-runs and 15-year lifecycle as 5c. The LP keeps the physics addend 1.63 €/MWh and gets a hard daily throughput constraint from a causal annual budget. The 365 EFC/yr budget and the ≤ 2 EFC/day limit are ASSUMED warranty terms. The 364-day window accrues 364 EFC. The addend-10 row reproduces 5c's 559,153 € exactly.

| Policy | Year-1 market cash (€) | Year-1 EFC | ≤ 365 EFC every year | SoH after 15 y | 15-y NPV (€) |
|---|---:|---:|---|---:|---:|
| Addend 10, no cap (published proxy) | 66,015 | 346 | yes | 80.5 % | 559,153 |
| Addend 1.63, no cap (reference, breaks the warranty) | 73,051 | 561 | no | 74.5 % | 605,679 |
| 1.63 + flat 1 EFC/day cap (unused allowance lost) | 65,641 | 356 | yes | 80.2 % | 554,890 |
| 1.63 + banked 365 EFC/yr budget, ≤ 2 EFC/day | 66,198 | 364 | yes | 80.0 % | 559,215 |
| 1.63 + banked budget + shadow addend ≤ 5 | 67,261 | 364 | yes | 80.0 % | **568,009** |
| 1.63 + banked budget + shadow addend ≤ 10 | 65,773 | 351 | yes | 80.4 % | 556,130 |
| 1.63 + banked budget + shadow addend ≤ 20 | 65,589 | 344 | yes | 80.6 % | 554,965 |
| Constant addend 8.77, tuned in-sample to 365 EFC (hindsight) | 66,740 | 365 | no (366–368 in later years) | 80.0 % | 563,929 |

Year-1 daily cash vs the addend-10 proxy (7-day block bootstrap, 90 %): flat cap −1.03 [−4.20, 2.06], banked +0.50 [−3.33, 4.57], shadow ≤5 +3.42 [−2.13, 8.39], shadow ≤10 −0.66 [−4.53, 2.55], shadow ≤20 −1.17 [−5.61, 2.91], hindsight constant +1.99 [0.75, 3.57] €/day.

**No significant gain over the proxy.** Making the warranty explicit works: the banked budget spends it exactly (364 of 364 EFC) and matches the proxy's NPV (+62 €), with no addend to tune. The best causal variant, shadow ≤ 5, adds +8.9 k€ NPV (+1.6 %) over the proxy and beats the in-sample constant addend (563.9 k€), so it moves cycles to high-spread days. But its year-1 daily CI includes 0, and λ_max = 5 was picked from three values on this same window. A flat 1 EFC/day cap is the worst capped option (−4.3 k€), because it cannot carry cycles from low-spread days. The proxy itself under-uses the budget (346 EFC) but front-loads cycles in Nov–Dec. Published figures keep the 5 €/MWh preset. Not comparable to the 65,473 € ML path.

### 5e. Out-of-sample (walk-forward) test of the warranty budgets (2026-11-20, v0.9.0)

Source: [`packages/forecast/results/EFC_OOS.md`](../packages/forecast/results/EFC_OOS.md), `efc_oos.json`, `efc_oos.png`, script `packages/forecast/scripts/run_efc_oos.py`; selection rule in `packages/forecast/src/gridpilot_forecast/policy_selection.py`; method in [`docs/DEGRADATION.md`](DEGRADATION.md). In 5d, λ_max and the constant addend were picked on the same year they were scored on. Here they are chosen on earlier years first. The windows are W1 2023-11-01 → 2024-10-30 (365 d), W2 2024-11-01 → 2025-10-30 (364 d) and W3 = the 5d window (364 d), all from the same Energy-Charts DE-LU day-ahead cache. Splits: W1 → W2, W2 → W3 and W1+W2 → W3. The lock, fee, SoH re-runs and lifecycle are the same as 5d. The W3 bank row reproduces 559,215 €.

| Calibration → test | Pool | Chosen | Test NPV (€) | Test EFC | Bank NPV (€) | Regret vs best feasible (€) |
|---|---|---|---:|---:|---:|---:|
| W1 → W2 | all | constant addend 10.93 (tuned on W1) | 504,734 | **435 (breaks warranty)** | 463,578 | n/a |
| W1 → W2 | budget-only | shadow ≤ 5 | 465,099 | 364 | 463,578 | 0 |
| W2 → W3 | all | constant addend 14.79 (tuned on W2) | 516,045 | 280 | 559,215 | 51,964 |
| W2 → W3 | budget-only | shadow ≤ 5 | **568,009** | 364 | 559,215 | 0 |
| W1+W2 → W3 | all | constant addend 12.86 | 545,234 | 325 | 559,215 | 22,775 |
| W1+W2 → W3 | budget-only | shadow ≤ 5 | **568,009** | 364 | 559,215 | 0 |

- **A tuned constant addend does not transfer.** The addend that lands on 365 EFC is 10.93, 14.79 and 8.79 €/MWh in W1, W2 and W3. Carried forward, it breaks the warranty (W2: 435 EFC) or leaves cycles unused (W3: 280 EFC, −52 k€ vs the best feasible policy). The addend-10 proxy also breaks the assumed warranty in W1 (408 EFC) and W2 (450 EFC); it only complied in W3.
- **Structural budgets always comply.** Flat, bank and shadow stay ≤ 365 EFC in every window, with no tuning.
- **λ_max = 5 is stable.** It is the best budget policy in every window (λ grid {2.5, 5, 10, 20}), so the walk-forward choice equals the hindsight best on every test window (regret 0). The 5d number 568,009 € therefore survives an out-of-sample choice.
- **The gain over the plain bank stays small and not significant.** Test-window daily cash, shadow ≤ 5 − bank: W1 → W2 +0.67 [−0.71, 2.08], W2 → W3 +2.92 [−2.05, 6.76] €/day (7-day block bootstrap, 90 %). NPV: +1.5 k€ (W2), +8.8 k€ (W3).
- Decision: recommend `bank` + shadow λ_max = 5 for warranty-bound assets (selected out of sample, never worse than bank here); keep `bank` as the conservative default; do not use a single tuned wear addend as a warranty control. Published figures keep the 5 €/MWh preset. Paper trading only.

### 5f. Warranty contract variants: nameplate-discharge basis and annual reset (2026-11-21, v0.10.0)

Source: [`packages/forecast/results/WARRANTY_VARIANTS.md`](../packages/forecast/results/WARRANTY_VARIANTS.md), `warranty_variants.json`, `warranty_variants.png`, script `packages/forecast/scripts/run_warranty_variants.py`; method in [`docs/DEGRADATION.md`](DEGRADATION.md). Physics addend 1.63 €/MWh per side, sourced fee, climatology lock. The contract forms are stylised and ASSUMED.

- **Part A (5d window, 15-y lifecycle).** Bank: efc **559,215 €** (reproduced) vs nameplate-discharge **578,917 €**. Shadow 5: **568,009 €** vs **585,650 €**. The nameplate basis allows 383 vs 364 EFC in year 1 and 535 vs 364 at SoH 0.7, and SoH ends at 78.3 / 78.6 % (below the 80 % EoL). Year-1 nameplate − efc: +2.25 [1.30, 3.15] (bank), +2.57 [1.36, 4.00] €/day (shadow 5).
- **Part B (W1 → W3 back to back, 1,093 days, SoH updated yearly).** Annual reset vs cumulative bank: **identical** (< 0.01 €/day) for every policy and basis, because the bank is empty at each anniversary. Nameplate − efc: +3.35 [2.74, 3.99] (bank), +3.63 [2.84, 4.45] €/day (shadow 5).
- Reading: the contract basis is worth more than the allocation rule. It is not free, though: the battery fades faster, and the NPV does not charge for the lower residual SoH.

### 5g. Warranty budget inside the tick-by-tick simulator (2026-11-21, v0.10.0)

Source: [`packages/simulator/benchmarks/EFC_BUDGET_SIM.md`](../packages/simulator/benchmarks/EFC_BUDGET_SIM.md), `efc_budget_sim.json`, script `packages/simulator/scripts/run_efc_budget_sim.py`. Hour-by-hour replay of 2025-11-01 → 2026-10-30, gate closure 12:00 Europe/Berlin D-1, rolling 90-day hour-of-day forecast with 100 warm-up days, D+1 planned from the projected midnight SoC. Cash is net of the sourced fee only, like the batch runs.

| Arm | Cash (€) | EFC | Batch reference (€) |
|---|---|---|---|
| wear 5, no budget | 69,303 | 456.0 | 69,535 (457.8 EFC) |
| wear 1.63, no budget | 72,728 | 558.9 | 73,051 (561.1 EFC) |
| wear 5, bank | 66,832 | 362.3 | – |
| wear 5, shadow 5 | 65,072 | 345.0 | – |
| wear 1.63, bank | 65,813 | 363.0 | 66,198 |
| wear 1.63, shadow 5 | 66,815 | 362.8 | 67,261 |
| wear 1.63, bank, nameplate basis | 66,602 | 382.4 | 67,017 |

- The simulator now matches the batch backtest within **0.3–0.7 %**. Before v0.10.0 it could not reproduce it, for three reasons. At 12:00 the new D+1 plan *replaced* the rest of day D, so afternoon and evening hours were never traded. D+1 was planned from the noon SoC. And simultaneous charge/discharge from the LP at negative prices crashed `apply_dispatch` on a full year.
- Shadow 5 on top of the 5 €/MWh preset over-restricts: −4.84 [−8.90, −1.07] €/day vs bank. At the physics addend, shadow vs bank is +2.75 [−2.13, 6.21] €/day (**not significant**, consistent with 5d/5e).

### 5h. Lifecycle NPV with terminal SoH credit and augmentation (2026-11-23, v0.11.0)

Source: [`packages/forecast/results/ASSET_VALUE.md`](../packages/forecast/results/ASSET_VALUE.md), `asset_value.json`, `asset_value.png`, script `packages/forecast/scripts/run_asset_value.py`; method in [`docs/DEGRADATION.md`](DEGRADATION.md#asset-value-terminal-soh-credit-and-augmentation-2026-11-23-v0110). Re-values the stored SoH re-runs of 5c and 5f (no LP re-solved; market-only NPVs reproduced exactly).

| Comparison (15-y NPV) | Market only (published) | + marginal SoH credit | + remaining-life credit | augmentation + marginal |
|---|---:|---:|---:|---:|
| Addend 0 − addend 5 (cycle share 50 %) | +34,433 € | +28,394 € | +4,238 € | +30,069 € |
| Best addend (cycle share 50 %) | 0 | 0 | 1.63 (flat 0–1.63) | 0 |
| Nameplate − EFC basis, bank | +19,702 € | +17,416 € | +8,271 € | +17,442 € |
| Nameplate − EFC basis, shadow 5 | +17,641 € | +15,746 € | +8,165 € | +15,746 € |

- Crediting residual SoH (and charging the deficit below the 80 % EoL) narrows the gains of heavy cycling but does **not** reverse any published decision under the consistent `marginal` convention. Only the strict remaining-life stress test moves the optimum to the physics addend 1.63 (50 % cycle share) or 10 (75 %).
- The nameplate-basis gain from v0.10.0 was overstated by 12 % (marginal) to 58 % (remaining life). It stays positive.
- Deterministic re-valuation under ASSUMED conventions (flat real cabinet cost 178.5 €/kWh, 7 % real, EoL 80 %); no CI. Paper trading only.


### 5i. ML forecast inside the tick-by-tick simulator (2026-11-29, v0.12.0)

Source: [`packages/simulator/benchmarks/ML_FORECAST_SIM.md`](../packages/simulator/benchmarks/ML_FORECAST_SIM.md), `ml_forecast_sim.json`, `ml_forecast_sim.png`, script `packages/simulator/scripts/run_ml_forecast_sim.py`; diagnostic `diag_batch_reopt.json` / `scripts/diag_batch_reopt.py`. Hour-by-hour replay 2025-11-01 → 2026-10-30, cost-aware LP locked at 12:00 D-1, D+1 from the projected midnight SoC, 100 warm-up days, sourced fee 0.015 €/MWh, wear 5 €/MWh (ASSUMED).

| Arm | Net after wear + fee (€) | % of PF oracle | Market cash net of fee (€) | EFC | P50 MAE (€/MWh) | P10–P90 coverage |
|---|---:|---:|---:|---:|---:|---:|
| rolling 90, strict (v0.10.0 default) | 60,183 | 72.1 % | 69,303 | 456.0 | 35.43 | 69.0 % |
| rolling 90, published (all of D-1) | 60,371 | 72.3 % | 69,491 | 456.0 | 35.31 | 69.2 % |
| **ML, published** | **79,130** | **94.8 %** | 88,638 | 475.4 | 16.62 | 71.0 % |
| ML, published, no warm-up | 79,486 | 95.2 % | 88,903 | 470.8 | 17.26 | 74.5 % |
| Batch ML, LP re-solved every hour (published path) | 65,473 | – | – | 411 cycles | – | – |
| Batch ML, LP solved once per day (diagnostic) | 78,762 | – | – | 472 cycles | – | – |

Perfect-foresight oracle 83,463 € (net, look-ahead, labelled). Daily differences (7-day block bootstrap, 400 draws, 90 % CI): ML − rolling 90 (published) **+52.60 [41.45, 64.47] €/day**; rolling 90 published − strict +0.52 [0.07, 1.09]; ML with − without warm-up −0.73 [−2.41, 0.32] (not significant).

- **The ML forecaster is worth about 19 k€/yr over the rolling quantiles when the schedule is locked at gate closure.** That matches the halved MAE (16.6 vs 35.3 €/MWh). Coverage is still below the nominal 80 %.
- **The published batch ML figure (65,473 €) is conservative.** Its strategy re-solves the LP every hour of D with the current realised price pinned; one solve per day in the same harness gives 78,762 €, within 0.5 % of the simulator. Hourly re-solving inside a day-ahead schedule is not possible for a DA bidder and loses 13.3 k€ here. The 65,473 € path stays published and labelled; other sections that say "not comparable to the 65,473 € ML path" still hold.
- **Caveat (not quantified):** day-ahead wind/solar TSO forecasts are due by 18:00 D-1, after the gate, and the cache stores the latest revision, so both ML figures may carry a little look-ahead through the fundamentals. A vintage (as-of-12:00) forecast archive would be needed to measure it.
- Paper trading only. Not real-money performance.

### 5j. Fundamentals publication time: how much of the ML lock is look-ahead? (2026-11-30, v0.13.0)

Source: [`packages/simulator/benchmarks/FUND_VINTAGE_SIM.md`](../packages/simulator/benchmarks/FUND_VINTAGE_SIM.md), `fund_vintage_sim.json`, `fund_vintage_sim.png`, daily cash `fund_vintage_daily_*.csv`, script `packages/simulator/scripts/run_fundamentals_vintage_sim.py`. Same harness as 5i (ML, published D-1 info set, 100 warm-up days, lock at 12:00 D-1, sourced fee, wear 5 ASSUMED). Only the TSO day-ahead fundamentals fed to the ML ensemble change (`gate_forecast.lag_fundamentals`):

* `latest` - the cached latest revision of the forecasts for D (v0.12.0);
* `lag1-res` - wind/solar forecasts for D replaced by the forecasts issued for D-1. Those are due by 18:00 on D-2 (Reg. (EU) 543/2013 Art. 14(2)(d)), so they are public at the 12:00 D-1 gate. Load kept: its day-ahead forecast is due 2 h before gate closure (Art. 6(2)(b)), though "updated when significant changes occur";
* `lag1-all` - load lagged too (most conservative);
* `none` - price-only ML ensemble (no fundamentals).

| Vintage | Net after wear + fee (€) | % of PF oracle | EFC | P50 MAE (€/MWh) | P10–P90 coverage |
|---|---:|---:|---:|---:|---:|
| latest (v0.12.0, reproduced) | 79,130 | 94.8 % | 475.4 | 16.62 | 71.0 % |
| lag1-res | 74,295 | 89.0 % | 479.3 | 26.72 | 74.8 % |
| lag1-all | 72,556 | 86.9 % | 489.8 | 26.63 | 74.1 % |
| price-only (none) | 74,475 | 89.2 % | 475.3 | 25.08 | 74.4 % |
| rolling 90, published (5i, for reference) | 60,371 | 72.3 % | 456.0 | 35.31 | 69.2 % |

Daily market-cash differences (7-day block bootstrap, 400 draws, 90 % CI): lag1-res − latest **−13.07 [−16.13, −10.23] €/day**; lag1-all − latest −17.27 [−22.07, −12.89]; price-only − latest −12.79 [−15.86, −9.87]; **lag1-res − price-only −0.28 [−2.77, 2.51]** (no difference); lag1-all − price-only −4.48 [−7.64, −1.51].

- **The whole fundamentals gain in v0.12.0 (~4.7 k€/yr, MAE 25.1 → 16.6) comes from same-day forecasts for D.** One-day-stale wind/solar forecasts add nothing over price-only ML, and a one-day-stale load forecast hurts (it carries the wrong weekday shape).
- **Strictly ex-ante ML figure: 74.3–74.5 k€** (89 % of the oracle), still **+14 k€/yr over the rolling quantiles** (60.4 k€). 79,130 € is an upper bound that is only reachable if the TSO forecasts for D are public before 12:00 D-1. Regulation guarantees only 18:00; whether and when an earlier issue is published is not checked here.
- Residual caveat for `lag1-res`: the cache holds the latest revision of the D-1 forecast, which may include intraday updates made on D-1 itself. Those concern D-1 hours, not D, so the remaining look-ahead is second order but not zero.
- Paper trading only. Not real-money performance.

### 5k. Fan calibration vs paper P&L on the ex-ante ML path (2026-12-01, v0.14.0)

Source: [`packages/simulator/benchmarks/FAN_CALIBRATION_SIM.md`](../packages/simulator/benchmarks/FAN_CALIBRATION_SIM.md), `fan_calibration_sim.json`, `fan_calibration_sim.png`; script `packages/simulator/scripts/run_fan_calibration_sim.py`; code `packages/forecast/src/gridpilot_forecast/fan_calibration.py`, `SimConfig(forecast="precomputed", fan_calibration=...)`.

Question (plan item 3): the ML fan under-covers (P10–P90 74.8 % with the strictly ex-ante `lag1-res` vintage). If the band is calibrated to 80 %, do the policies that read P10/P90 earn more?

Harness: as 5j (2025-11-01 → 2026-10-30, lock at 12:00 D-1, published D-1 info set, 100 warm-up days, fee 0.015 €/MWh sourced, wear 5 €/MWh ASSUMED, 1 MW / 2 MWh). One ML run (reproduces **74,295 €**) stores its daily fans; every arm replays them (`forecast="precomputed"`; exact, since the fan depends only on public history).

Method: online conformal quantile tracking (Angelopoulos, Candès & Tibshirani, NeurIPS 2023, "P" control; cf. adaptive conformal inference, Gibbs & Candès, NeurIPS 2021). One additive margin per tail is fixed at each gate and used for all hours of D; when D is public (at the next gate), each margin moves by `lr × (miss share of the applied band − 0.10)`. P50 unchanged. lr in €/MWh per scored day: **48 pre-declared**, 24 and 120 as sensitivity. A first version that updated hour by hour inside the day against the raw fan did not track the target (coverage 0.772 / 0.751 / 0.708) because misses cluster within days; it was replaced before publishing.

| Arm (lr) | Coverage | Below P10 | Above P90 | Width (€/MWh) | Pinball P10 / P90 | Lock (€) | Quantile bids (€) | Water-value bids (€) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| raw | 74.8 % | 10.4 % | 14.7 % | 75.9 | 7.67 / 6.78 | 74,295 | 5,719 | 36,495 |
| qt 24 | 79.3 % | 10.5 % | 10.2 % | 88.6 | 7.52 / 6.66 | 74,295 | 5,654 | 36,020 |
| **qt 48** | **79.4 %** | 10.4 % | 10.2 % | 91.6 | 7.58 / 6.83 | 74,295 | 5,624 | 35,976 |
| qt 120 | 79.6 % | 10.3 % | 10.2 % | 106.0 | 7.80 / 7.58 | 74,295 | 5,365 | 35,623 |

Daily market-cash differences vs raw (7-day block bootstrap, 400 draws, 90 % CI): quantile bids −0.13 [−1.13, 0.72] / **−0.18 [−1.40, 0.86]** / −0.78 [−2.55, 0.79]; water-value bids −1.18 [−3.00, 0.68] / **−1.18 [−3.32, 1.02]** / −2.26 [−4.90, 0.26] €/day (lr 24 / 48 / 120). Lock: identical (0.00).

- **Coverage is fixed; profit is not.** The miss was almost all in the upper tail (14.7 % above P90), which tracking brings to 10.2 %. The lower tail was already at 10 %, but its margin still swings (−40 … +100 €/MWh over the year), widening the band by 16 €/MWh at lr 48.
- **No policy earns more.** The cost-aware lock reads only P50, so it is unchanged by construction. The bid policies lose slightly, more with larger steps; every CI includes 0. Interval scores barely move (pinball P10 improves 7.67 → 7.58, P90 worsens 6.78 → 6.83 at lr 48): coverage was bought mainly with width.
- Bid curves remain far below the lock (water-value −116.50 [−134.69, −96.77], quantile −205.42 [−230.97, −178.69] €/day at lr 48), so calibration does not close the bid-vs-lock gap (the gap is bid placement, see 5b).
- Decision: keep `fan_calibration="none"` as the default; use `quantile_tracking` when the bands are reported as risk ranges (they are then close to nominal). Paper trading only. Not real-money performance.

### 5l. CVaR LP on the ML fan's own errors (2026-12-03, v0.15.0)

Source: [`packages/simulator/benchmarks/CVAR_FAN_SIM.md`](../packages/simulator/benchmarks/CVAR_FAN_SIM.md), `cvar_fan_sim.json`, `cvar_fan_sim_daily_cash.csv`, `cvar_fan_sim.png`. Script: `packages/simulator/scripts/run_cvar_fan_sim.py`. Code: `gridpilot_forecast.cvar_lp.fan_residual_scenarios` and `SimConfig(cvar_scenarios="fan_residual")`.

Question (plan item 2): the CVaR LP used to be fed raw price history. Does it help to feed it the ML fan's own recent errors instead, `P50(D) + (realised − P50)` over the last 60 public delivery days?

Harness: as 5j/5k. The ex-ante `lag1-res` fans are replayed, and the lock reproduces **74,295 €**. The pre-declared arm is `fan_residual` with λ = 2 and α = 5 %.

| Arm | Net (€) | EFC | Worst-5 %-days mean (€/day) | Loss days (sum €) | Δ vs lock €/day [90 % CI] |
|---|---:|---:|---:|---:|---|
| lock | 74,295 | 479 | 15.1 | 3 (−21) | — |
| history λ0 / λ2 | 70,495 / 65,769 | 475 / 462 | 10.2 / 16.3 | 4 (−29) / 1 (−18) | −10.66 [−14.59, −5.65] / −24.37 [−31.21, −17.02] |
| fan_residual λ0 | 75,028 | 477 | 10.4 | 4 (−45) | **+1.90 [0.47, 4.27]** |
| fan_residual λ0.5 | 73,587 | 462 | 7.7 | 4 (−19) | −2.92 [−4.71, −0.85] |
| **fan_residual λ2** | 71,182 | 442 | −0.2 | 1 (−3) | **−10.57 [−12.93, −8.18]** |
| fan_residual λ5 | 68,595 | 427 | 0.0 | 0 (0) | −18.52 [−21.18, −15.37] |

- **Fan-residual scenarios beat history scenarios** by +12.56 [8.30, 16.70] €/day at λ0 and +13.79 [6.70, 20.47] €/day at λ2.
- **The risk-neutral λ0 arm edges past the lock** (+1.90 €/day, +733 €/yr). This is a sensitivity arm, so the margin is small.
- **The pre-declared λ2 arm is a negative result: −10.57 €/day.** It trims the worst day (−14.4 → −3.1 €), the loss days (3 → 1) and EFC (−8 %). However, the worst-5 %-days mean *falls* by 15.2 [8.2, 23.4] €/day, because the LP sits out 20 days. The lock's downside was already tiny, so there was little to insure.
- The ID re-opt layer is not stacked, because the ID = DA proxy would overwrite the risk choice (see [`docs/CVAR.md`](CVAR.md#v0150-scenarios-from-the-ml-fans-own-errors-2026-12-03)). The lock stays the default. Paper trading only. Not real-money performance.

### 5m. Fill-learned shading of schedule-anchored bids (2026-12-04, v0.16.0)

Source: [`packages/simulator/benchmarks/ANCHORED_BIDS_SIM.md`](../packages/simulator/benchmarks/ANCHORED_BIDS_SIM.md), `anchored_bids_sim.json`, `anchored_bids_sim_daily_cash.csv`, `anchored_bids_sim.png`. Script: `packages/simulator/scripts/run_anchored_bids_sim.py`. Code: `gridpilot_forecast.fill_learning` and `SimConfig(policy="anchored_bids", anchored_shade=...)`.

Question (plan item 1 remainder): can the bid *limit* on the locked P50 schedule, learned causally from realised fills, beat the price-taking lock? Planned charge is bid at `P50 + k (P90 − P50)`, planned discharge at `P50 − k (P50 − P10)`. `k = inf` is the lock. The pre-declared `learned` arm picks k from {0, 0.25, 0.5, 1, 2, 4, inf} at each gate. It does this by replaying the last 60 public delivery days with their own fan, plan and realised start SoC (price-taker ASSUMED; end-of-day energy valued at η × the day's median price, ASSUMED).

Harness: as 5j–5l. The lock reproduces **74,295 €**, and anchored k = inf reproduces it exactly.

| Arm | Net (€) | EFC | Fill share | Worst-5 %-days mean (€/day) | Loss days | Δ vs lock €/day [90 % CI] |
|---|---:|---:|---:|---:|---:|---|
| lock | 74,295 | 479 | 1.000 | 15.1 | 3 | — |
| k = 0 / 0.5 / 1 | 27,149 / 48,650 / 62,631 | 114 / 261 / 379 | 0.24 / 0.55 / 0.79 | −184.9 / −153.9 / −67.3 | 49 / 37 / 21 | −149.60 / −82.42 / −37.55 (all CIs < 0) |
| k = 2 | 72,939 | 453 | 0.945 | 1.9 | 6 | −5.19 [−8.07, −2.36] |
| k = 4 | 74,193 | 471 | 0.982 | 8.6 | 5 | −0.75 [−2.30, 0.59] |
| **learned (pre-declared)** | **74,305** | 479 | 0.999 | 15.1 | 3 | **−0.0001 [−0.0003, 0.0000]** |

- **Negative result: a limit on the planned volume never beats the price-taking lock.** Net falls monotonically as the limit tightens. Forecast errors shift whole days, so a per-hour "better than my forecast" test fills one leg of a charge/discharge pair and skips the other (k = 0: 49 loss days).
- The learner sees this in its own replays. It chose k = inf on 241 days, 4 on 97 and 2 on 25 (10 fallback days), and market cash is identical to the lock. The +10 €/yr comes only from 0.1 % less throughput (wear). That is a tie, not a gain.
- The lock stays the default. A spread-aware placement (limits on the charge/discharge price difference, block or linked orders) is the open follow-up. Paper trading only. Not real-money performance.

### 5n. Spread-aware linked block family (2026-12-05, v0.17.0)

Paper only. Same harness as 5i-5m (2025-11-01 → 2026-10-30, ex-ante `lag1-res` ML fans replayed, gate 12:00 D-1,
sourced fee, wear 5 €/MWh ASSUMED). The lock reproduces 74,295 €. `policy="spread_blocks"` submits each day's locked
cycle as one linked fill-or-kill family (parent BUY on the charge hours, child SELL on the discharge hours; EUPHEMIA 5.4.1
rules; SDAC limits −500/−600 to +4,000 €/MWh). It executes iff cash ≥ m × (fee + wear) × throughput and the discharge VWAP ≥ 0.

| Arm | Net (€) | EFC | Families both / none | Net loss days | Δ net vs lock €/day [90 % CI] |
|---|---:|---:|---|---:|---|
| lock | 74,295 | 479.3 | - | 9 | - |
| m = 0 | 74,369 | 476.5 | 359 / 3 | 6 | +0.21 [+0.05, +0.42] |
| m = 0.5 | 74,421 | 472.8 | 356 / 6 | 3 | +0.35 [+0.14, +0.60] |
| **m = 1 (pre-declared)** | **74,434** | 469.2 | 353 / 9 | 0 | **+0.38 [+0.16, +0.65]** |
| m = 2 | 73,976 | 428.3 | 323 / 39 | 0 | −0.88 [−1.43, −0.45] |
| m = 5 | 69,491 | 333.3 | 249 / 113 | 0 | −13.20 [−16.94, −9.72] |

The pre-declared arm rejects 9 families. Those are exactly the lock's 9 net-loss days (−0.9 to −32.4 €, sum −139.9 €),
and every other day is identical. The gain is real but small (+0.19 %). It is wear avoided: on market cash alone it is
−0.17 [−0.46, +0.03] €/day. No parent-only (charge-only) outcome occurred, and one one-sided day kept the lock.
Decision: the lock stays the default, and `spread_blocks` with m = 1 is the recommended variant where an SAB portfolio
exists. Not real-money performance. Source: [`SPREAD_BLOCKS_SIM.md`](../packages/simulator/benchmarks/SPREAD_BLOCKS_SIM.md).

### 5o. Exclusive Links: candidate cycles chosen by the exchange (2026-12-06, v0.18.0)

Paper only. Same harness as 5i-5n (lock reproduces 74,295 €). `policy="exclusive_links"` submits up to six
candidate cycles per day as one EPEX Exclusive Links family: one exclusive BUY parent per candidate (charge hours)
and one single-period SELL child per discharge hour (EPEX Operational Rules 16 Apr 2025: 24 exclusive blocks per
family, 25 children per parent, 1 period per child; EUPHEMIA 5.4.1 / 5.4.2). The exchange keeps at most one parent,
the valid one with the largest surplus. Candidates are fixed at the 12:00 gate: lock (P50), P50 shifted ±1 h,
LPs on P10 and P90, and P50 with a one-EFC cap.

| Arm | Net (€) | EFC | Lock kept (of accepted) | Net loss days | Δ net vs lock €/day [90 % CI] |
|---|---:|---:|---:|---:|---|
| lock | 74,295 | 479.3 | - | 9 | - |
| lock only, m = 1 | 74,624 | 468.2 | 353 / 353 | 0 | +0.90 [+0.29, +1.73] |
| lock + early + late, m = 1 | 76,133 | 468.8 | 246 / 354 | 0 | +5.05 [+3.65, +6.07] |
| **all six, m = 1 (pre-declared)** | **78,065** | 455.7 | 131 / 355 | 0 | **+10.36 [+8.27, +12.83]** |
| all six, m = 0 | 77,786 | 489.6 | 130 / 361 | 6 | +9.59 [+7.36, +12.00] |

Market cash alone (no wear) for the pre-declared arm: +9.07 [+6.98, +11.28] €/day; PF capture 89.0 % → 93.5 %.
Imbalance proxy from dropped children: 3.6 MWh in the year. Price taker, no paradoxical rejection and no SAB fee are
ASSUMED, and they matter more here because the exchange selects on the clearing price. Decision: recommended variant
where an SAB portfolio exists; the lock stays the default. Not real-money performance. Source:
[`EXCLUSIVE_LINKS_SIM.md`](../packages/simulator/benchmarks/EXCLUSIVE_LINKS_SIM.md).

### 5p. Price-impact stress test of the lock and of Exclusive Links (2026-12-07, v0.19.0)

Paper only. Same harness as 5i-5o. This replaces the price-taker assumption with a linear own-volume impact. The
1 MW unit stands for one of N identical units bidding as one portfolio, and every tick pays p + k·q with
k = slope × N. The slope is a **PROXY**: the within-day OLS slope of the DA price on the TSO day-ahead residual-load
forecast, estimated only on hours before the window (2023-01 → 2025-10): **3.57 €/MWh per GW** (in-window check
4.00). Exclusive Links families are cleared on each alternative's own impacted prices. Pre-declared: xlinks all6 m = 1
minus the lock at N = 1,000 MW.

| Fleet N (MW) | Lock net (€) | Xlinks net (€) | Xlinks − lock €/day [90 % CI] | Lock net-loss days | Xlinks no-cycle days |
|---:|---:|---:|---|---:|---:|
| 0 (price taker) | 74,295 | 78,065 | +10.36 [+8.27, +12.83] | 9 | 7 |
| 100 | 73,666 | 77,474 | +10.46 [+8.34, +12.92] | 9 | 7 |
| 500 | 71,152 | 75,006 | +10.59 [+8.24, +13.28] | 16 | 9 |
| **1,000** | **68,009** | **72,163** | **+11.41 [+8.99, +14.29]** | 25 | 13 |
| 2,000 | 61,724 | 66,790 | +13.92 [+11.28, +16.80] | 51 | 32 |

The price-taker assumption is fine up to about 100 MW (under 1 % of net). At 1 GW the lock loses 8.5 % and Exclusive
Links 7.6 %. The Exclusive Links advantage survives and grows, because impact-aware clearing picks smaller cycles
(one-EFC candidate 29 → 41 days) and rejects more days. The lock's LP ignores its own impact, so the widening gap is an
upper bound. An impact-aware lock LP is the fair next baseline. Impact-aware clearing is not uniformly better than
repricing the taker choice: −88 € at 500 MW, because of path dependence through SoC. Not real-money performance.
Source: [`PRICE_IMPACT_SIM.md`](../packages/simulator/benchmarks/PRICE_IMPACT_SIM.md).

## 6. Post-DA re-optimisation — proxy-only

Source: [`packages/forecast/results/INTRADAY_IMBALANCE.md`](../packages/forecast/results/INTRADAY_IMBALANCE.md). Same climatology DA lock as the bidding study (60,379 EUR). **PROXY_ID_EQ_DA** and **PROXY_REBAP_EQ_DA** (Energy-Charts has no public ID series; official reBAP was not fetchable). These figures are **not** a measured ID-index or official reBAP backtest.

| Policy | Net EUR | Δ vs locked DA | Δ€/day (90% CI) |
|---|---:|---:|---|
| Locked DA schedule (climatology P50) | 60,379 | — | — |
| Post-DA re-opt, full ID close | **83,394** | **+23,015** | **+63.23 [52.36, 73.28]** |
| Same, ASSUMED 20% unfilled at reBAP proxy | 83,408 | +23,029 | +63.27 [52.40, 73.32] |

The 20% unfilled case is **€14** higher only because it avoids ECC ID fees of 0.035 €/MWh on leftover volume; that is not an official reBAP effect. Design: [INTRADAY.md](INTRADAY.md).

## 7. Cost-aware CVaR frontier

Source: [`packages/forecast/results/CVAR_FRONTIER.md`](../packages/forecast/results/CVAR_FRONTIER.md), `packages/forecast/results/cvar_frontier.json`. Sourced fees, α = 5%, last 60 causal daily paths, window **8,736** h. Not a re-run of the 65,473 EUR ML path.

| λ | Net EUR | Mean €/day | OOS CVaR₅% loss € |
|---:|---:|---:|---:|
| 0 | 69,622 | 191.27 | 18.56 |
| 0.5 | 68,905 | 189.30 | 11.47 |
| 1 | 67,864 | 186.44 | 9.09 |
| 2 | 66,718 | 183.29 | 6.34 |
| 5 | 63,743 | 175.12 | 6.68 |
| 10 | 61,178 | 168.07 | 4.21 |

λ = 1–2 **improved** the trade-off. **λ = 5 did not** improve OOS CVaR versus λ = 2 (6.68 vs 6.34). Design: [CVAR.md](CVAR.md).

## 8. Near-live paper pilot

Source: [`results/live/LIVE_PILOT.md`](../results/live/LIVE_PILOT.md). Re-run **2026-11-10** (Asia/Karachi), sourced fee preset. Window **2026-10-28 → 2026-11-10** (14 days / 336 h). Latest published Energy-Charts DE-LU day in that run: **2026-11-10**. Paper trading only.

| Check | Result |
|---|---|
| Forecast MAE | ML+fund+CQR **39.20** vs naive **75.68** €/MWh |
| Forecast RMSE | ML **46.89** vs naive **84.12** €/MWh |
| P10–P90 coverage | **52.4%** (nominal 80%; short window) |
| ML gross / net cash | **3,816** / **3,351** € (capture **88.9%** / **87.0%** of PF) |
| Threshold gross / net | 1,261 / 1,051 € |
| PF gross / net | 4,293 / 3,852 € |
| Next delivery day | **2026-11-11** (DA not yet published as of that run): 4h charge / 4h discharge / 16h hold, P50 mean **351.48** €/MWh |

Coverage on this short, high-price window remains well below 80%.

## 9. Earlier short window (kept for continuity)

**2026-08-01 → 2026-10-15**, **1,824** h, price-only ML: threshold **9,993** € · climatology LP **14,145** € · ML **14,358** € · PF **25,228** € (ML **56.9%** of PF). That short sample understated the value of fundamentals. Package READMEs under `packages/core`, `packages/data`, `packages/risk`, and `packages/strategies` also report this window.

## 10. Simulator demo

Source: [`docs/SIMULATOR.md`](SIMULATOR.md). Synthetic `normal` scenario, seed 0, 168 h, paper only, re-run with the v0.10.0 simulator fixes (2026-11-21): ML net **383.52**, threshold **0**, PF oracle **546.42**. Before the fixes, ML net was 150.37, because the afternoon of every delivery day was dropped at gate closure. These are demo-path figures, not the 12-month backtest; for a historical year see 5g.

## Source files

| File | Role |
| --- | --- |
| `packages/forecast/results/long_window_eval.json` | 12-month forecast eval |
| `packages/forecast/results/costs_mondrian_equity.json` | Assumed-cost accounting-only table |
| `packages/forecast/results/cost_aware_tight_mondrian.json` | Cost-aware LP + tight Mondrian |
| `packages/forecast/results/sourced_fees_backtest.json` | Sourced-fee cost-aware re-run |
| `packages/forecast/results/GATE_CLOSURE_BIDDING.md` | Bid-curve backtest |
| `packages/forecast/results/INTRADAY_IMBALANCE.md` | ID / imbalance proxies |
| `packages/forecast/results/CVAR_FRONTIER.md` | CVaR frontier |
| `results/live/LIVE_PILOT.md` | Near-live paper pilot |
| `packages/backtest/figures/` | Equity and coverage plots |

### 5q. Impact-aware planning: a fair lock baseline under own price impact (2026-12-17, v0.20.0)

Paper only. Same harness and PROXY slope (3.57 EUR/MWh per GW) as 5p. The cost-aware LP now plans sum p q - k q^2 (8-segment piecewise-linear envelope) for the lock and every Exclusive Links candidate. Settlement is unchanged.

| Fleet MW | Lock taker / aware (EUR) | Xlinks taker / aware (EUR) | Lock aware - taker (EUR/day) | Xlinks aware - lock aware (EUR/day) |
|---|---|---|---|---|
| 250 | 72,723 / 72,722 | 76,588 / 76,467 | -0.00 [-0.68, +0.50] | +10.29 [+8.11, +12.78] |
| 1,000 (pre-declared) | 68,009 / 68,489 | 72,163 / 71,841 | +1.32 [-0.03, +2.54] | +9.21 [+7.06, +11.32] |
| 2,000 | 61,724 / 64,143 | 66,790 / 66,983 | +6.65 [+4.73, +8.38] | +7.80 [+5.99, +9.20] |

The impact-aware lock spreads the same cycle over more hours (mean active |q| 0.89 -> 0.60 MW at 1 GW). The gain is not significant at 1 GW but clear at 2 GW. Against this fair baseline the Exclusive Links edge shrinks with fleet size, instead of growing as in 5p. Impact-aware candidates do not improve Exclusive Links (-0.88 / +0.53 EUR/day, n.s.).

Source: [`IMPACT_AWARE_SIM.md`](../packages/simulator/benchmarks/IMPACT_AWARE_SIM.md).

### 5r. Price-impact slope by residual-load bucket (2026-12-18, v0.21.0)

Paper only. Same harness as 5q with impact-aware planning. The own-impact PROXY slope is estimated per quintile of the TSO day-ahead residual-load forecast on pre-window data: 3.68 / 3.17 / 3.33 / 3.14 / 4.07 EUR/MWh per GW (linear 3.57). Each hour uses the slope of its bucket.

| Fleet MW | Lock linear / bucket (EUR) | Xlinks linear / bucket (EUR) | Lock bucket - linear (EUR/day) | Xlinks bucket - lock bucket (EUR/day) |
|---|---|---|---|---|
| 1,000 (pre-declared) | 68,489 / 68,390 | 71,841 / 71,697 | -0.27 [-0.44, -0.10] | +9.08 [+7.02, +11.01] |
| 2,000 | 64,143 / 63,905 | 66,983 / 66,713 | -0.65 [-0.87, -0.45] | +7.72 [+6.02, +9.11] |

The bucket slope costs slightly more because the unit trades in the steeper low- and high-residual-load hours. The Exclusive Links edge is essentially unchanged, so the v0.20.0 conclusion is robust to the linear-slope assumption. PROXY, not measured impact.

Source: [`BUCKET_IMPACT_SIM.md`](../packages/simulator/benchmarks/BUCKET_IMPACT_SIM.md).


### 5s. Expanded Exclusive Links candidate generators (2026-12-19, v0.22.0)

Pre-declared primary (price taker, N = 0): **ext13 - all6 +1.89 EUR/day [95 % CI +1.44, +2.49]** (net 78,752 vs 78,065 EUR per 1 MW unit-year; lock 74,295). ext13 - lock +12.25 [+9.77, +15.59]. At the 1 GW impact-aware fleet (linear slope PROXY): ext13 - all6 **+2.55 [+1.76, +3.67]**, ext13 - lock +11.76 [+9.12, +14.78] (net 72,770 / 71,841 / 68,489).

Attribution vs all6 at N = 0: shift +0.25 [+0.06, +0.50], quantile +0.85 [+0.63, +1.14], vol +1.09 [+0.66, +1.62] EUR/day. ext13 accepted the lock on 84 days (all6: 131); two_cycle was always a duplicate of the lock. Paper only; PROXY/ASSUMED labels and full tables in [`XLINKS_CANDIDATES_SIM.md`](../packages/simulator/benchmarks/XLINKS_CANDIDATES_SIM.md).

### 5t. Causal Exclusive Links candidate pruning (2026-12-20, v0.23.0)

Pre-declared primary (price taker, N = 0): **adapt6 - all6 -2.36 EUR/day [95 % CI -4.02, -0.52]** (net 77,205 vs 78,065 EUR per 1 MW unit-year; ext13 78,752; lock 74,295): the causal top-6 rule **loses** to the hand-picked six. adapt6 - ext13 -4.25 [-6.14, -2.45]; adapt6 - lock +8.00 [+6.01, +10.46]. At the 1 GW impact-aware fleet (linear slope PROXY): adapt6 - all6 -1.33 [-2.62, +0.30] (n.s.; net 71,359 vs 71,841).

Diagnosis: two_cycle is always a duplicate of the lock, so under the pre-declared rule (duplicates inherit the copied schedule's value) it scored as high as the lock and wasted a slot on 356 of 363 days (mean 3.18 distinct alternatives submitted vs 5.36 for all6). POST-HOC, not a headline: with duplicates scored 0 (`xlinks_prune_dup_value="zero"`) adapt6_distinct - all6 is **-0.03 [-0.43, +0.44]** (null) and still -1.91 [-2.54, -1.41] below ext13; it mostly re-selects the all6 members (early 354, p90 342, late 313, p10 308 days). Reading: the ext13 gain comes from submitting *more* alternatives at once, not from picking better ones; a causal 28-day trailing mean cannot predict which extra candidate will win tomorrow. Full tables in [`XLINKS_PRUNING_SIM.md`](../packages/simulator/benchmarks/XLINKS_PRUNING_SIM.md).

### 5u. Previous-year out-of-sample re-test of the Exclusive Links candidate menu (2026-12-24, v0.24.0)

Unchanged v0.22.0 menus replayed on 2024-11-01 -> 2025-10-30 (364 days) with ex-ante ML lag1-res fans. Pre-declared primary (price taker, N = 0): **ext13 - all6 +1.05 EUR/day [95 % CI +0.46, +1.57]** (net 72,239 vs 71,857 EUR per 1 MW unit-year; lock 67,930), against +1.89 [+1.44, +2.49] in the reference window. ext13 - lock +11.84 [+9.26, +14.95]; all6 - lock +10.79 [+8.26, +13.63]. At the 1 GW impact-aware fleet (linear slope PROXY 3.31 EUR/MWh per GW, fitted before the window): ext13 - all6 **+1.63 [+1.20, +2.17]** (reference +2.55).

Attribution vs all6 at N = 0: shift +0.05 [0.00, +0.12], quantile +0.77 [+0.52, +1.05], vol +0.34 [-0.19, +0.79] (n.s.; reference +1.09). ext13 lost to all6 on exactly one day, 2025-05-10 (-87.63 EUR): it accepted vol_hi, which had one out-of-the-money sell child dropped and charged at 11:00 (-22.88 EUR/MWh) instead of 14:00 (-110.51). Post-hoc, without that day: +1.29 [+0.95, +1.69]. At 1 GW ext13 never lost a day to all6. Reading: the larger menu's gain repeats on a second year but is smaller, and the volatility generators are the least stable part. Full tables in [`XLINKS_OOS_SIM.md`](../packages/simulator/benchmarks/XLINKS_OOS_SIM.md).

### 5v. Dropped-child-aware Exclusive Links candidates (2026-12-25, v0.25.0)

Opt-in `SimConfig.xlinks_dropped_child_aware` (default off): a candidate whose plan discharges in hours where its own ex-ante price path is below the sell floor is re-optimised on that path with discharge forbidden there, so the submitted schedule does not rely on sell children that are expected to be rejected. Tested on the previous-year window 2024-11-01 -> 2025-10-30 (primary) and the reference window 2025-11-01 -> 2026-10-30 (check).

Pre-declared primary (previous year, price taker, N = 0): **ext13+aware - ext13 +0.365 EUR/day [95 % CI 0.000, +0.980]** (net 72,371.79 vs 72,238.84 EUR per 1 MW unit-year); better on 2 days, worse on 0, tied on 362. Reference-window check: **+0.518 [+0.008, +1.440]** (78,940.61 vs 78,751.91); better on 5, worse on 0. The 2025-05-10 day: ext13 362.41 -> 450.04, equal to all6 and the lock, so the -87.63 EUR loss is removed; the other previous-year gain is 2025-06-19 (+45.32). The largest reference gain is 2026-05-01 (+156.49), where the unchanged family accepted "early" with a dropped sell child. all6+aware - all6: +0.134 [0.000, +0.392] and +0.484 [0.000, +1.397]. ext13+aware - all6+aware: +1.279 [+0.947, +1.697] and +1.921 [+1.468, +2.504]. At the 1 GW impact-aware fleet: 0.000 (previous year, identical every day) and +0.050 [-0.005, +0.129] (reference; 3 days better, 2 slightly worse).

Reading: the fix works on the failure it targets and never hurt at N = 0, but dropped children that cost money are rare, so the mean gain is small and the primary CI touches zero. Default stays off. Limits: the ex-ante path is only a predictor of child rejection; children dropped despite a forecast above the floor are not handled. Full tables in [`XLINKS_DROPPED_CHILD_SIM.md`](../packages/simulator/benchmarks/XLINKS_DROPPED_CHILD_SIM.md).

### 5w. Three-year stability of Exclusive Links + dropped-child-aware candidates (2026-12-26, v0.26.0)

The unchanged v0.25.0 arms (lock, all6, all6+dca, ext13, ext13+dca) were replayed on three non-overlapping 12-month windows: W1 2023-11-01 -> 2024-10-30 (365 days, new, not used by any earlier Exclusive Links result), W2 2024-11-01 -> 2025-10-30 and W3 2025-11-01 -> 2026-10-30 (364 days each). Ex-ante ML lag1-res gate-closure fans, 1 MW / 2 MWh, sourced fees + ASSUMED wear 5 EUR/MWh. W2 and W3 reproduce v0.25.0 exactly.

Pre-declared primary (W1, price taker, N = 0): **ext13+dca - ext13 +0.230 EUR/day [95 % CI +0.000, +0.668]** (net 54,544.82 vs 54,460.90 EUR per 1 MW unit-year); better on 3 days (2023-12-27 +65.99, 2023-12-25 +14.01, 2024-03-29 +3.91), worse on 0. W2 +0.365 [+0.000, +0.980], W3 +0.518 [+0.008, +1.440]. Pooled over 1,093 days (7-day blocks resampled within each window): **+0.371 [+0.067, +0.829]**; never worse on any day.

ext13 - all6: +1.416 [+0.952, +1.851] (W1), +1.048 [+0.457, +1.569] (W2), +1.886 [+1.435, +2.490] (W3); pooled **+1.450 [+1.145, +1.761]**, positive in every realised-spread tercile. ext13+dca - lock pooled +11.821 [+10.276, +13.195]. By realised daily spread tercile (descriptive), the dca gain is +0.038 [+0.000, +0.126] (low), +0.279 [+0.014, +0.701] (mid) and +0.798 [+0.000, +1.942] (high).

Walk-forward: choosing the arm with the best mean daily net on earlier windows selected ext13+dca for W2 and for W3; it was the best arm in both test windows (regret 0). At 1 GW (linear own-impact slope PROXY fitted before each window) the dca gain is pooled +0.024 [+0.003, +0.051].

Reading: over three years dca never hurt as a price taker and adds a small average gain concentrated on a few days (10 of 1,093) and on higher-spread days. The ext13 menu gain over all6 is stable across years. Caveat: on W1 ext13 lost to all6 on 2024-10-17 (-11.88 EUR), and dca did not repair that day, so dca does not cover every way ext13 can lose to all6. Three windows are still a small sample for an effect on about 1 % of days. dca stays opt-in, default off. Full tables in [`XLINKS_MULTIYEAR_SIM.md`](../packages/simulator/benchmarks/XLINKS_MULTIYEAR_SIM.md).


### 5x. Scenario check for sell children dropped despite a forecast above the floor (2026-12-27, v0.27.0)

v0.25.0 dca flags a discharge hour only when the candidate's own ex-ante path is below the sell floor. v0.27.0 adds discharge hours whose fan-residual scenario probability (last 60 public delivery days) of a realised price below the sell floor is >= threshold (0.5 tested; 0.3 and 0.7 as sensitivity), and re-optimises the candidate with discharge forbidden there. Opt-in, default off. Same three windows as v0.26.0, ex-ante ML lag1-res fans, 1 MW / 2 MWh.

Pre-declared primary (W1, price taker, N = 0): **ext13+sdp50 - ext13+dca 0.000 EUR/day [95 % CI 0.000, 0.000]**. W2, W3 and pooled are also 0.000, with identical daily nets on all 1,093 days. sdp50 - ext13 equals the dca gain (pooled +0.371 [+0.067, +0.829]). Threshold 0.3 - dca: pooled +0.001 [+0.000, +0.003]; threshold 0.7: no change. At 1 GW (linear slope PROXY): 0.000.

Reading: negative result. The scenario check replanned more candidates (36 / 14 / 48 at threshold 0.5) but never changed the daily net relative to dca. It stays off by default.

2024-10-17 (W1, ext13 - all6 = -11.88 EUR): both menus selected p90 for that delivery day, with the same accepted surplus 335.67 EUR and no dropped children. The difference is the state of charge carried over from 16 October, when ext13 selected two_cycle and ended the day at SoC 0.050 while all6 selected p90 and ended at 0.426 holding energy bought at 20:00. Over 16-17 October ext13 nets 530.27 EUR vs 496.86 EUR for all6, so the single-day loss is a calendar-day boundary effect. Full tables in [`XLINKS_SCENARIO_DROP_SIM.md`](../packages/simulator/benchmarks/XLINKS_SCENARIO_DROP_SIM.md).

### 5y. Joint price-and-impact scenario LP (2026-12-29, v0.28.0)

A firm daily schedule is optimised over 20 causal scenarios that pair ML forecast errors with daily **PROXY** impact slopes.
Two windows, 726 days; each day starts and ends at 50 % SoC. See [SCENARIO_IMPACT_SIM.md](../packages/simulator/benchmarks/SCENARIO_IMPACT_SIM.md).

Pre-declared primary (W2, 1,000 MW, fixed impact): **joint CVaR − P50 fixed impact −7.32 EUR/day [90 % CI −9.86, −4.27]**
(53,823 vs 56,480 EUR). W3 at 1,000 MW: −1.80 [−3.65, +0.62]. The risk-averse joint LP reduces loss days at W2 and 1,000 MW from 19 to 15.
Secondary result: the risk-neutral scenario LP has the highest net in all six window/fleet combinations;
at 1,000 MW it gains +3.53 [+1.63, +6.13] EUR/day (W2) and +3.77 [+1.33, +6.41] (W3) over P50 fixed impact.
Defaults unchanged. Paper trading only.

![Joint scenario LP](../packages/simulator/benchmarks/scenario_impact_sim.png)

### 5z. Risk-neutral scenario LP ablation (2026-12-31, v0.29.0)

**Paper trading only.** Script `packages/simulator/scripts/run_scenario_ablation_sim.py` -> [`SCENARIO_ABLATION_SIM.md`](../packages/simulator/benchmarks/SCENARIO_ABLATION_SIM.md), json, daily csv and chart. Same data, battery (1 MW / 2 MWh, day-cyclic), costs and windows as 5y; reproduces the v0.28.0 P50 and risk-neutral daily values to 5e-5 EUR. Helper `gridpilot_forecast.scenario_impact_lp.ablation_inputs`.

The v0.28.0 risk-neutral arm changed two planning inputs at once: the price path (P50 + mean past forecast error by Berlin clock hour over 20 of the previous 60 days) and the impact slope (mean of those days' daily PROXY slopes). Five deterministic arms separate them.

| Window | Fleet | P50 + hourly bias − P50 | P50 + level bias − P50 | recent slope − P50 | both − hourly bias |
|---|---:|---:|---:|---:|---:|
| W2 | 0 | +2.72 [+1.02, +5.13] | +0.04 [−0.22, +0.29] | 0.00 | 0.00 |
| W2 | 1 GW | **+3.47 [+1.56, +6.09]** (pre-declared primary) | +0.04 [−0.10, +0.17] | −0.20 [−0.49, +0.04] | +0.06 [−0.14, +0.23] |
| W2 | 2 GW | +3.50 [+1.34, +6.37] | −0.01 [−0.35, +0.25] | −0.75 [−1.56, −0.10] | −0.04 [−0.53, +0.41] |
| W3 | 0 | +1.72 [−0.34, +4.10] | +0.04 [−0.18, +0.28] | 0.00 | 0.00 |
| W3 | 1 GW | +3.70 [+1.38, +6.38] | −0.14 [−0.31, +0.01] | −0.33 [−0.99, +0.07] | +0.06 [−0.14, +0.27] |
| W3 | 2 GW | +4.69 [+2.20, +8.11] | −0.17 [−0.38, +0.08] | −0.99 [−1.69, −0.30] | −0.11 [−0.64, +0.51] |

EUR/day per 1 MW unit, fixed-impact settlement, 7-day block bootstrap, 90 % CI.

- The gain is the hourly **shape** correction, not the level: a level-only shift is worth about zero, and the recent impact slope alone is neutral to negative (worse at 2 GW). Adding it on top of the bias correction changes nothing.
- Why: the ex-ante ML P50 is too flat. Mean daily max−min spread W2 104.2 (P50) vs 132.4 (actual); the hourly correction restores 127.7. W3: 119.4 / 142.0 / 144.4. The hourly MAE gets worse (W2 23.02 → 24.33; W3 26.71 → 27.24) while the schedule value improves: MAE is not the right target for a storage schedule.
- Mean level correction +1.97 / +3.47 EUR/MWh, realised P50 bias +1.47 / +3.78, but their day-to-day correlation is only 0.04 / 0.03: the level part is not predictable from the last 60 days.
- Defaults unchanged. Next: test the hourly shape correction as an option inside the main simulator path (lock LP and Exclusive Links candidates), on W1 as well.

### 5aa. Forecast correction in the main simulator (2027-01-01, v0.30.0)

**Paper trading only.** Optional `SimConfig.forecast_correction` / `--forecast-correction hourly|shape|level`,
default off ([method](FORECAST_CORRECTION.md)). Main simulator, price taker, three windows, 1,093 days.
Data: Energy-Charts / SMARD DE-LU, CC BY 4.0. Costs: ECC clearing fee 0.015 EUR/MWh (lower bound; current EPEX trading
fee unavailable in the public price list) plus ASSUMED wear of 5 EUR/MWh, catalogued in
`packages/backtest/src/gridpilot_backtest/fees.py`. All six uncorrected baseline runs reproduce the published
v0.27.0 net values exactly. W1 cold-starts; W2 and W3 warm-start from the preceding window.

#### Net value (EUR)

| window | lock | lock_hourly | lock_shape | lock_level | ext13 | ext13_hourly |
|---|---:|---:|---:|---:|---:|---:|
| w1_2023_24 | 50,712 | 51,297 | 51,253 | 50,718 | 54,461 | 54,664 |
| w2_2024_25 | 67,930 | 69,136 | 69,155 | 67,925 | 72,239 | 72,832 |
| w3_2025_26 | 74,295 | 74,760 | 74,767 | 74,256 | 78,752 | 79,098 |

#### Paired differences, EUR/day [95 % CI]

| window | lock_hourly_minus_lock | lock_shape_minus_lock | lock_level_minus_lock | ext13_hourly_minus_ext13 |
|---|---:|---:|---:|---:|
| w1_2023_24 | +1.60 [-0.18, +3.23] | +1.48 [-0.29, +3.07] | +0.02 [-0.01, +0.06] | +0.56 [-0.68, +2.04] |
| w2_2024_25 | +3.31 [+1.25, +6.22] | +3.36 [+1.27, +6.27] | -0.02 [-0.29, +0.27] | +1.63 [-0.22, +4.55] |
| w3_2025_26 | +1.28 [-0.31, +3.05] | +1.30 [-0.29, +3.12] | -0.11 [-0.28, +0.04] | +0.95 [-0.62, +2.69] |
| pooled | +2.06 [+0.99, +3.20] | +2.05 [+0.96, +3.18] | -0.03 [-0.15, +0.08] | +1.04 [+0.06, +2.23] |


Intervals are 95 % CIs from a 7-day moving-block bootstrap (1,000 draws, seed 0).

- Pre-declared primary, W1 lock hourly − lock: **+1.60 EUR/day [−0.18, +3.23]**; the interval includes zero.
- Hourly correction increases net value in all three windows for both the lock and Exclusive Links. Pooled:
  **+2.06 [+0.99, +3.20] EUR/day** for the lock and **+1.04 [+0.06, +2.23]** for Exclusive Links ext13.
- Shape-only correction gives nearly the same gain (+2.05 pooled); level-only correction does not (−0.03).
- As before, hourly MAE worsens slightly in every window while the forecast daily spread moves closer to the actual spread.
- The feature remains opt-in; defaults are unchanged. These are historical paper results, not real-money performance.

![Forecast correction](../packages/simulator/benchmarks/forecast_correction_sim.png)

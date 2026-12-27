# Scenario check for sell children dropped despite a forecast above the floor (v0.27.0, run 2026-12-27)

**Paper trading only.** No orders, no exchange connectivity.

Windows (same as v0.26.0), ex-ante ML lag1-res gate-closure fans, 1 MW / 2 MWh unit, sourced fees + ASSUMED wear 5 EUR/MWh, Energy-Charts / SMARD DE-LU day-ahead (CC BY 4.0):

| Window | Period | Days |
|---|---|---|
| W1 | 2023-11-01 -> 2024-10-30 | 365 |
| W2 | 2024-11-01 -> 2025-10-30 | 364 |
| W3 | 2025-11-01 -> 2026-10-30 | 364 |

## Question

v0.25.0 dropped-child-aware (dca) candidates flag a discharge hour only when the candidate's own ex-ante price path is below the sell floor (0 EUR/MWh). A single-period sell child can also be rejected when that path is above the floor but the realised price falls below it. v0.27.0 adds a scenario check: for each candidate, fan-residual scenarios (today's P50 plus the ML fan's own errors on the last 60 delivery days already public at gate closure, v0.15.0) are shifted to the candidate's own path, and a discharge hour is flagged when the share of scenarios below the sell floor is at least a threshold. The candidate is re-optimised with discharge forbidden in the flagged hours, as in v0.25.0. With no scenarios (fewer than 10 past days, the first 10 days of each window) the rule reduces exactly to v0.25.0. Opt-in: `SimConfig.xlinks_scenario_drop_threshold` / `--xlinks-scenario-drop-threshold`, default off.

Pre-declared before the run:

* **PRIMARY** W1, N = 0 (price taker): ext13 + scenario-drop (threshold 0.5) minus ext13 + dca, daily net EUR, 7-day moving-block bootstrap 95 % CI (1000 draws, seed 0).
* Stability: the same contrast on W2, W3 and pooled over the three windows (blocks resampled within each window).
* Secondary, N = 0: scenario-drop(0.5) minus ext13; thresholds 0.3 and 0.7 minus dca. N = 1,000 MW impact-aware (linear own-impact slope PROXY fitted before each window): scenario-drop(0.5) minus dca.

Reproduction: lock, ext13 and ext13+dca reproduce v0.26.0 on all three windows (W1 ext13 54,460.90, ext13+dca 54,544.82; W2 72,238.84 / 72,371.79; W3 78,751.91 / 78,940.61).

## Results

| Window | Arm | N (MW) | Net EUR/yr | Days with flagged candidates | Candidates replanned | Days with scenario-only flags |
|---|---|---|---|---|---|---|
| W1 | ext13 | 0 | 54,460.90 | - | - | - |
| W1 | ext13+dca | 0 | 54,544.82 | - | - | - |
| W1 | ext13+sdp50 | 0 | 54,544.82 | 8 | 36 | 2 |
| W1 | ext13+sdp30 | 0 | 54,545.81 | 14 | 53 | 10 |
| W1 | ext13+sdp70 | 0 | 54,544.82 | 8 | 30 | 0 |
| W2 | ext13+dca / sdp50 / sdp30 / sdp70 | 0 | 72,371.79 / 72,371.79 / 72,371.79 / 72,371.79 | - / 13 / 18 / 13 | - / 14 / 20 / 14 | - / 0 / 5 / 0 |
| W3 | ext13+dca / sdp50 / sdp30 / sdp70 | 0 | 78,940.61 / 78,940.61 / 78,940.61 / 78,940.61 | - / 15 / 18 / 14 | - / 48 / 59 / 47 | - / 2 / 7 / 1 |
| W1 / W2 / W3 | ext13+dca and ext13+sdp50 | 1000 | 48,407.28 / 66,402.93 / 72,788.76 (both arms) | | | |

| Contrast, EUR/day [95 % CI] | W1 (PRIMARY window) | W2 | W3 | Pooled, 3 years |
|---|---|---|---|---|
| **N=0 sdp50 - dca** | **0.000 [0.000, 0.000]** | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | **0.000 [0.000, 0.000]** |
| N=0 sdp50 - ext13 | +0.230 [+0.000, +0.668] | +0.365 [+0.000, +0.980] | +0.518 [+0.008, +1.440] | +0.371 [+0.067, +0.829] |
| N=0 sdp30 - dca | +0.003 [+0.000, +0.008] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | +0.001 [+0.000, +0.003] |
| N=0 sdp70 - dca | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] |
| N=1000 sdp50 - dca | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] |

sdp50 - dca: better on 0 days, worse on 0 days, in every window (1,093 days).

## Reading

* **Negative result.** The scenario check re-optimised more candidates than dca (for example 36 vs the dca replans on W1, on 8 flagged days), and on 2 / 0 / 2 days it flagged discharge hours that the path-below-floor rule did not. But at threshold 0.5 the daily net is identical to dca on every day of all three years, as a price taker and at 1 GW. The re-planned candidates were not the ones the exchange selected, or the change did not alter the executed schedule's value.
* Threshold 0.3 adds +0.003 EUR/day on W1 only (pooled +0.001, CI touches zero): negligible. Threshold 0.7 changes nothing.
* The scenario check keeps the dca gain over plain ext13 (+0.371 pooled) but adds nothing to it. It stays opt-in and off by default; dca remains the simpler option.

## Why 2024-10-17 was a loss day for ext13 against all6

v0.26.0 noted that on W1 ext13 lost 11.88 EUR to all6 on 2024-10-17 and dca did not repair it. Replaying W1 all6 and ext13 (N = 0) shows why:

| Delivery day | all6 chosen (accepted surplus) | ext13 chosen (accepted surplus) | all6 daily net | ext13 daily net | ext13 - all6 |
|---|---|---|---|---|---|
| 2024-10-15 | lock (172.63) | p25 (172.97) | 172.63 | 172.97 | +0.34 |
| 2024-10-16 | p90 (185.88) | two_cycle (194.60) | 149.31 | 194.60 | +45.29 |
| 2024-10-17 | p90 (335.67) | p90 (335.67) | 347.55 | 335.67 | **-11.88** |
| 2024-10-18 | lock (187.79) | p75 (189.20) | 187.79 | 189.20 | +1.41 |

* On 17 October both menus selected the same alternative, p90, with the same accepted surplus (335.67 EUR) and no dropped children. The executed hours on 17 October are the same apart from the first charge.
* The difference comes from the state of charge carried over from 16 October. On 16 October ext13 selected two_cycle, which charged 0.416 MWh at 20:00 (65.31 EUR/MWh) and discharged 0.375 MWh at 22:00 (35.14 EUR/MWh), ending the day at SoC 0.050. all6 selected p90, which charged 0.791 MWh at 20:00 and held it, ending at SoC 0.426.
* all6 therefore started 17 October with stored energy and bought only 0.104 MWh at 04:00 (10.01 EUR/MWh), while ext13 bought 0.895 MWh at 04:00. The energy all6 sold on the morning of 17 October had been bought on 16 October, so its cost sits on 16 October in the calendar-day accounting.
* Over 16-17 October together, ext13 nets 530.27 EUR against 496.86 EUR for all6 (+33.41 EUR). The 2024-10-17 "loss" is a day-boundary effect of calendar-day net accounting, not a worse choice on that delivery day. No dropped child was involved, which is why dca and the scenario check do not change it.

Limits: paper trading on historical DA prices; price taker at N = 0; linear own-impact slope PROXY at 1 GW; fan-residual scenarios are an ASSUMED error distribution around each candidate path; three windows.

Files: `xlinks_scenario_drop_sim.json`, `xlinks_scenario_drop_sim_daily_net.csv`; module `packages/forecast/src/gridpilot_forecast/xlinks_scenario_drop.py`; script `packages/simulator/scripts/run_xlinks_scenario_drop_sim.py` (needs the ML fan dumps in `packages/simulator/results/dumps/`, gitignored).

# Three-year stability of Exclusive Links + dropped-child-aware candidates (v0.26.0, run 2026-12-26)

**Paper trading only.** No orders, no exchange connectivity. Three non-overlapping 12-month windows, 1,093 delivery days in total:

| Window | Period | Days | Role |
|---|---|---|---|
| W1 | 2023-11-01 -> 2024-10-30 | 365 | new year, not used by any earlier Exclusive Links result (primary) |
| W2 | 2024-11-01 -> 2025-10-30 | 364 | previous year (v0.24.0 / v0.25.0 primary) |
| W3 | 2025-11-01 -> 2026-10-30 | 364 | reference window (v0.22.0) |

Ex-ante ML lag1-res gate-closure fans (published info set, weekly refits on past data only), 1 MW / 2 MWh unit, sourced fees + ASSUMED wear 5 EUR/MWh, Energy-Charts / SMARD DE-LU day-ahead (CC BY 4.0). Arms are unchanged from v0.25.0: lock, all6, all6+dca, ext13, ext13+dca (dca = opt-in dropped-child-aware replanning).

## Question

v0.25.0 found a small, never-negative gain from dropped-child-aware replanning on two windows (+0.365 and +0.518 EUR/day as a price taker), driven by a handful of days. Does the gain, and the gain of the ext13 menu over all6, hold on a third, earlier year? And would a walk-forward choice among the arms, using only earlier years, have picked the best arm?

Pre-declared before the run:

* **PRIMARY** W1, N = 0 (price taker): ext13+dca minus ext13, daily net EUR, 7-day moving-block bootstrap 95 % CI (1000 draws, seed 0).
* Stability, N = 0: ext13+dca - ext13, ext13+dca - all6, ext13 - all6, ext13+dca - lock on each window and pooled over the three windows (blocks resampled within each window, so no block crosses a window boundary).
* Secondary: N = 1,000 MW impact-aware, linear own-impact slope PROXY fitted only on data before each window (W1 3.52, W2 3.31, W3 3.57 EUR/MWh per GW): ext13+dca - ext13.
* Breakdown, N = 0: contrasts by tercile of the realised daily DA price spread (max - min) within each window. Descriptive only; realised prices are never used to place an order.
* Walk-forward: choose among lock / all6 / all6+dca / ext13 / ext13+dca by mean daily net on earlier windows, score on the next window against ext13 and against the best arm of that window.

Reproduction checks: W2 and W3 reproduce v0.25.0 exactly (W2 ext13 72,238.84, ext13+dca 72,371.79; W3 ext13 78,751.91, ext13+dca 78,940.61). The W1 lock (50,711.85) equals the separately generated ML fan run for that window.

## Results

| Window | Arm | N (MW) | Net EUR/yr | Net EUR/day | Loss days | Candidates replanned |
|---|---|---|---|---|---|---|
| W1 | lock | 0 | 50,711.85 | 138.94 | 21 | - |
| W1 | all6 | 0 | 53,944.17 | 147.79 | 0 | - |
| W1 | all6+dca | 0 | 53,948.09 | 147.80 | 0 | 12 |
| W1 | ext13 | 0 | 54,460.90 | 149.21 | 0 | - |
| W1 | ext13+dca | 0 | 54,544.82 | 149.44 | 0 | 30 |
| W1 | ext13 | 1000 | 48,399.74 | 132.60 | 0 | - |
| W1 | ext13+dca | 1000 | 48,407.28 | 132.62 | 0 | 27 |
| W2 | lock / all6 / ext13 / ext13+dca | 0 | 67,930.43 / 71,857.34 / 72,238.84 / 72,371.79 | | | |
| W3 | lock / all6 / ext13 / ext13+dca | 0 | 74,294.59 / 78,065.32 / 78,751.91 / 78,940.61 | | | |

| Contrast, EUR/day [95 % CI] | W1 (PRIMARY window) | W2 | W3 | Pooled, 3 years |
|---|---|---|---|---|
| **N=0 ext13+dca - ext13** | **+0.230 [+0.000, +0.668]** | +0.365 [+0.000, +0.980] | +0.518 [+0.008, +1.440] | **+0.371 [+0.067, +0.829]** |
| N=0 ext13+dca - all6 | +1.646 [+1.085, +2.242] | +1.413 [+1.012, +1.881] | +2.405 [+1.606, +3.540] | +1.821 [+1.446, +2.310] |
| N=0 ext13 - all6 | +1.416 [+0.952, +1.851] | +1.048 [+0.457, +1.569] | +1.886 [+1.435, +2.490] | +1.450 [+1.145, +1.761] |
| N=0 ext13+dca - lock | +10.501 [+8.555, +11.885] | +12.202 [+9.672, +15.199] | +12.764 [+10.002, +16.250] | +11.821 [+10.276, +13.195] |
| N=0 all6+dca - all6 | +0.011 [+0.000, +0.032] | +0.134 [+0.000, +0.392] | +0.484 [+0.000, +1.397] | +0.209 [+0.008, +0.580] |
| N=1000 ext13+dca - ext13 | +0.021 [+0.000, +0.053] | 0.000 [0.000, 0.000] | +0.050 [-0.005, +0.129] | +0.024 [+0.003, +0.051] |

Daily detail, N = 0:

* ext13+dca - ext13: W1 better on 3 days, worse on 0 (2023-12-27 +65.99, 2023-12-25 +14.01, 2024-03-29 +3.91); W2 better on 2, worse on 0; W3 better on 5, worse on 0. Never worse on any of the 1,093 days.
* ext13 - all6: W1 better on 99 days, worse on 1 (2024-10-17, -11.88). W2 worse on 1 day (2025-05-10, -87.63, removed by dca). W3 never worse.
* ext13+dca - all6: W1 worse on 1 day (2024-10-17, -11.88; the dca rule does not act on that day), W2 and W3 never worse.

Volatility regimes (pooled, N = 0), terciles of realised daily spread within each window:

| Contrast | vol_lo | vol_mid | vol_hi |
|---|---|---|---|
| ext13+dca - ext13 | +0.038 [+0.000, +0.126] | +0.279 [+0.014, +0.701] | +0.798 [+0.000, +1.942] |
| ext13+dca - all6 | +1.478 [+1.118, +1.967] | +1.904 [+1.311, +2.684] | +2.083 [+1.210, +3.249] |
| ext13 - all6 | +1.440 [+1.086, +1.938] | +1.625 [+1.125, +2.238] | +1.285 [+0.551, +1.868] |

Median daily spread rose across the three years: 92.12, 117.03, 141.07 EUR/MWh (days with a negative-price hour: 93, 105, 86).

Walk-forward arm choice (N = 0):

| Trained on | Tested on | Selected | Selected - ext13, EUR/day [95 % CI] | Best arm in test | Regret |
|---|---|---|---|---|---|
| W1 | W2 | ext13+dca | +0.365 [0.000, +0.980] | ext13+dca | 0.000 |
| W1 + W2 | W3 | ext13+dca | +0.518 [+0.008, +1.440] | ext13+dca | 0.000 |

![Three-year stability](xlinks_multiyear_sim.png)

## Reading

* **Primary (W1):** the dropped-child-aware gain repeats on the new earlier year, +0.230 EUR/day, but the CI lower bound is +0.000 and the gain sits on 3 of 365 days. Same pattern as W2.
* **Pooled over three years** the dca gain is +0.371 EUR/day [+0.067, +0.829]: small, positive, and never negative on a day as a price taker. The gain is largest on high-spread days (+0.798) and negligible on low-spread days (+0.038).
* **The ext13 menu gain over all6 is stable**: +1.05 to +1.89 EUR/day per window, pooled +1.450 [+1.145, +1.761], positive in every spread tercile.
* **Walk-forward** selection picked ext13+dca both times and it was the best arm in both test windows (regret 0). This is consistent with dca never being worse, not proof of a large edge.
* **1 GW:** the dca effect stays near zero (+0.024 pooled).
* One caveat on W1: ext13 lost to all6 on 2024-10-17 (-11.88 EUR), and dca did not repair it, so dca does not cover every way ext13 can lose to all6.

Decision: keep dca opt-in and off by default, as in v0.25.0. The three-year evidence supports "never hurts as a price taker, small average gain", not a change of default.

Limits: paper trading on historical DA prices; price taker at N = 0; linear own-impact slope PROXY at 1 GW; regime labels use realised delivery-day prices (descriptive); three windows are still a small sample for an effect that acts on about 1 % of days; the ML fans for W1 were generated with the same pipeline as the other windows.

Files: `xlinks_multiyear_sim.json`, `xlinks_multiyear_sim_daily_net.csv`, `xlinks_multiyear_sim.png`; module `packages/simulator/src/gridpilot_simulator/multiyear.py`; script `packages/simulator/scripts/run_xlinks_multiyear_sim.py` (needs the ML fan dumps `ml_lag1res_raw_fans_w1.json`, `ml_lag1res_raw_fans_prev.json` and `ml_lag1res_raw_fans.json` in `packages/simulator/results/dumps/`, gitignored).

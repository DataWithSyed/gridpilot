# Expanded Exclusive Links candidate generators (v0.22.0, run 2026-12-19)

**Paper trading only.** No orders, no exchange connectivity. Window 2025-11-01 -> 2026-10-30 (364 delivery days), ex-ante ML fan (published info set), 1 MW / 2 MWh unit, sourced fees + ASSUMED wear 5 EUR/MWh, Energy-Charts / SMARD DE-LU day-ahead (CC BY 4.0).

## Candidate generators (`gridpilot_forecast.exclusive_links`)

| Name | Path the LP plans on (all from the gate-closure fan) |
|---|---|
| lock, early, late, p10, p90, one_cycle | v0.18.0 set (`all6`) |
| early2 / late2 | P50 shifted 2 h earlier / later |
| p25 / p75 | midpoint of P10-P50 / P50-P90 (linear-interpolation **PROXY**; the fan has no 25/75 quantiles) |
| vol_hi / vol_lo | daily mean + 1.5 / 0.75 x (P50 - mean) |
| two_cycle | P50 with a two-EFC throughput cap |

Presets: `all6`, `shift` (+early2, late2), `quantile` (+p25, p75), `vol` (+vol_hi, vol_lo), `ext13` (all 13). Identical schedules are submitted once; at most 24 exclusive blocks per family (EPEX SDAC parameter). ext13 submitted at most 12 distinct alternatives (mean 9.1 at N = 0).

## Results

| Arm | N (MW) | Net EUR/yr | EUR/day | Net loss days |
|---|---|---|---|---|
| lock | 0 | 74,295 | 204.11 | 9 |
| all6 | 0 | 78,065 | 214.47 | 0 |
| shift | 0 | 78,155 | 214.71 | 0 |
| quantile | 0 | 78,373 | 215.31 | 0 |
| vol | 0 | 78,461 | 215.55 | 0 |
| **ext13** | 0 | **78,752** | **216.35** | 0 |
| lock | 1000 | 68,489 | 188.16 | 17 |
| all6 | 1000 | 71,841 | 197.37 | 0 |
| **ext13** | 1000 | **72,770** | **199.92** | 0 |

Daily net differences (7-day moving-block bootstrap, 1000 draws, 95 %, seed 0):

| Comparison | Mean EUR/day | 95 % CI |
|---|---|---|
| **PRIMARY N=0 ext13 - all6** | **+1.89** | [+1.44, +2.49] |
| N=0 ext13 - lock | +12.25 | [+9.77, +15.59] |
| N=0 all6 - lock | +10.36 | [+7.97, +13.50] |
| N=0 shift - all6 | +0.25 | [+0.06, +0.50] |
| N=0 quantile - all6 | +0.85 | [+0.63, +1.14] |
| N=0 vol - all6 | +1.09 | [+0.66, +1.62] |
| N=1000 ext13 - all6 | +2.55 | [+1.76, +3.67] |
| N=1000 ext13 - lock | +11.76 | [+9.12, +14.78] |
| N=1000 all6 - lock | +9.21 | [+6.80, +11.90] |

Accepted candidate (days), ext13 N = 0: lock 84, p90 52, p10 35, p25 32, p75 31, vol_hi 31, early 30, late 24, one_cycle 18, vol_lo 11, early2 5, late2 3, two_cycle 0 (always identical to the uncapped lock, so deduplicated); none accepted 6, one-sided fallback 1. At N = 1000: vol_hi 74, p90 46, p75 45, vol_lo 33, lock 31, p10 26, p25 26, late 26, early 24, one_cycle 15, early2 3, late2 2.

## Reading

Small, positive and outside zero: the larger menu adds about 1.9 EUR/day (+0.9 %) over all6 as price taker and 2.6 EUR/day under the 1 GW impact PROXY, where vol_hi (a bolder cycle planned with the impact envelope) is chosen most often. Two-hour shifts add little; quantile and volatility generators carry most of the gain. two_cycle is redundant in this harness.

ASSUMED / limits: price taker at N = 0; linear own-impact slope PROXY at 1 GW; no paradoxically rejected blocks; hourly blocks vs the hourly mean of 15-min prices; the exchange picks with realised prices (that is the product, not lookahead). The candidate list was fixed before the run; one window, no out-of-sample re-test of the menu.

Files: `xlinks_candidates_sim.json`, `xlinks_candidates_sim_daily_net.csv`, `xlinks_candidates_sim.png`; script `packages/simulator/scripts/run_xlinks_candidates_sim.py`.

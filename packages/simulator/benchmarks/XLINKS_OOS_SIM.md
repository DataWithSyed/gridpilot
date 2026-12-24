# Previous-year out-of-sample re-test of the Exclusive Links candidate menu (v0.24.0, run 2026-12-24)

**Paper trading only.** No orders, no exchange connectivity. Previous-year window 2024-11-01 -> 2025-10-30 (364 delivery days); reference window of v0.22.0/v0.23.0: 2025-11-01 -> 2026-10-30. Ex-ante ML lag1-res gate-closure fans (published info set, weekly refits on past data only), 1 MW / 2 MWh unit, sourced fees + ASSUMED wear 5 EUR/MWh, Energy-Charts / SMARD DE-LU day-ahead (CC BY 4.0). Candidate menus lock / all6 / ext13 and the attribution arms shift / quantile / vol are unchanged from v0.22.0.

## Question

v0.22.0 found ext13 - all6 +1.89 [+1.44, +2.49] EUR/day as a price taker on one 12-month window, and its report listed "one window, no out-of-sample re-test of the menu" as a limit. Does the gain of the larger menu repeat on the preceding year?

Pre-declared before the run: **PRIMARY** N = 0 (price taker) ext13 - all6, daily net EUR, 7-day moving-block bootstrap 95 % CI (1000 draws, seed 0). Secondary: N = 0 ext13 - lock, all6 - lock; N = 1,000 MW impact-aware (linear own-impact slope PROXY, re-estimated on 2023-01-01 -> 2024-10-31, before the previous-year window: 3.31 EUR/MWh per GW, within-day R2 0.74) the same contrasts; N = 0 attribution arms shift / quantile / vol - all6.

The previous-year lock reproduces the separately generated ML fan run for that window (67,930 EUR net after wear and fee).

## Results (previous year)

| Arm | N (MW) | Net EUR/yr | EUR/day | Net loss days |
|---|---|---|---|---|
| lock | 0 | 67,930 | 186.62 | 15 |
| all6 | 0 | 71,857 | 197.41 | 0 |
| shift | 0 | 71,875 | 197.46 | 0 |
| quantile | 0 | 72,137 | 198.18 | 0 |
| vol | 0 | 71,983 | 197.75 | 0 |
| **ext13** | 0 | **72,239** | **198.46** | 0 |
| lock | 1000 | 62,202 | 170.88 | 24 |
| all6 | 1000 | 65,811 | 180.80 | 0 |
| **ext13** | 1000 | **66,403** | **182.43** | 0 |

Daily net differences, previous year vs the v0.22.0 reference window:

| Comparison | Previous year, mean EUR/day [95 % CI] | Reference window (v0.22.0) |
|---|---|---|
| **PRIMARY N=0 ext13 - all6** | **+1.05 [+0.46, +1.57]** | +1.89 [+1.44, +2.49] |
| N=0 ext13 - lock | +11.84 [+9.26, +14.95] | +12.25 [+9.77, +15.59] |
| N=0 all6 - lock | +10.79 [+8.26, +13.63] | +10.36 [+7.97, +13.50] |
| N=0 shift - all6 | +0.05 [0.00, +0.12] | +0.25 [+0.06, +0.50] |
| N=0 quantile - all6 | +0.77 [+0.52, +1.05] | +0.85 [+0.63, +1.14] |
| N=0 vol - all6 | +0.34 [-0.19, +0.79] (n.s.) | +1.09 [+0.66, +1.62] |
| N=1000 ext13 - all6 | +1.63 [+1.20, +2.17] | +2.55 [+1.76, +3.67] |
| N=1000 ext13 - lock | +11.54 [+9.14, +14.16] | +11.76 [+9.12, +14.78] |
| N=1000 all6 - lock | +9.91 [+7.61, +12.27] | +9.21 [+6.80, +11.90] |

Accepted candidate (days), ext13 N = 0: lock 89, p90 56, p75 38, p10 31, early 29, late 29, p25 25, one_cycle 23, vol_hi 21, vol_lo 8, early2 3, late2 1; none accepted 9, one-sided fallback 1. At N = 1000: vol_hi 61, p90 50, p75 48, vol_lo 34, late 30, lock 30, p10 28, one_cycle 25, p25 21, early 16, early2 4.

## The 2025-05-10 loss day (diagnosis)

As a price taker, ext13 beat all6 on 95 days, tied on 268 and lost on exactly one: **2025-05-10, -87.63 EUR**. That single day makes May 2025 the only month with a negative monthly mean (-1.55 EUR/day). On that day ext13 accepted **vol_hi**, whose clearing value (463.38) was above the lock (450.04) that all6 accepted, but vol_hi had one out-of-the-money sell child dropped. With that discharge hour rejected, vol_hi charged at 11:00 (-22.88 EUR/MWh) and 13:00 (-114.53) instead of 13:00 and 14:00 (-110.51) as the lock did, so it was paid about 88 EUR less for charging while discharging the same evening hours (20:00-21:00). So the alternative that looked best at clearing produced the worse realised schedule: dropping a sell child leaves the parent's charge hours in place, and here they moved to a less negative hour. POST-HOC, not a headline: excluding 2025-05-10, ext13 - all6 at N = 0 is +1.29 [+0.95, +1.69] EUR/day. At the 1 GW impact-aware fleet, ext13 never lost a day to all6 (168 better, 196 tied).

## Reading

The ext13 gain over all6 **repeats** on the previous year, but it is smaller: +1.05 vs +1.89 EUR/day as a price taker and +1.63 vs +2.55 at 1 GW; both CIs stay above zero. The Exclusive Links edge over the lock is stable (about +11 to +12 EUR/day in both years). Among the added generators, the quantile arm repeats (+0.77), while the volatility arm, the largest contributor in the reference window (+1.09), is not distinguishable from zero here (+0.34) and is the arm behind the 2025-05-10 loss. The 2 h shifts add essentially nothing (+0.05).

ASSUMED / limits: price taker at N = 0; linear own-impact slope PROXY at 1 GW; no paradoxically rejected blocks; hourly blocks vs the hourly mean of 15-min prices; the exchange picks with realised prices (that is the product, not lookahead). The previous year lies *before* the window on which the menu was evaluated, so this is a second-window robustness check, not a forward test; the ML fans are walk-forward, but model and menu design choices were made with the later window in view.

Files: `xlinks_oos_sim.json`, `xlinks_oos_sim_daily_net.csv`, `xlinks_oos_sim.png`; script `packages/simulator/scripts/run_xlinks_oos_sim.py` (needs the previous-year ML fan dump `packages/simulator/results/dumps/ml_lag1res_raw_fans_prev.json`, gitignored).

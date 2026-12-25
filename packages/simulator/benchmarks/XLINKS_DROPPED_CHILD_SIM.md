# Dropped-child-aware Exclusive Links candidates (v0.25.0, run 2026-12-25)

**Paper trading only.** No orders, no exchange connectivity. Two 12-month windows: previous year 2024-11-01 -> 2025-10-30 (364 delivery days, the v0.24.0 out-of-sample window) and reference 2025-11-01 -> 2026-10-30 (364 days). Ex-ante ML lag1-res gate-closure fans, 1 MW / 2 MWh unit, sourced fees + ASSUMED wear 5 EUR/MWh, Energy-Charts / SMARD DE-LU day-ahead (CC BY 4.0).

## Question

v0.24.0 found one day on which ext13 lost to all6: **2025-05-10, -87.63 EUR**. ext13 accepted **vol_hi**, whose plan was charge 11:00, discharge 12:00, charge 13:00 and 14:00, discharge 20:00-21:00. The 12:00 sell child (floor 0) cleared at -58.48 and was dropped; the battery stayed full after 13:00, so the accepted 14:00 charge (-110.51) was clipped and the executed schedule charged at 11:00 (-22.88) instead. The exchange valued vol_hi on its full parent volume (463.38 vs lock 450.04), including the charge that could not physically happen. Every candidate is planned by an LP that assumes all of its hours execute.

v0.25.0 adds an opt-in flag, `SimConfig.xlinks_dropped_child_aware` (CLI `--xlinks-dropped-child-aware`, default off). For each candidate, discharge hours where the candidate's **own ex-ante price path** is below the sell floor are treated as sell children expected to be rejected. The candidate is re-optimised on the same path with discharge forbidden in those hours (repeated if the new plan discharges in further below-floor hours) and the re-optimised plan is submitted instead. No realised delivery-day price is used. On 2025-05-10 this turns vol_hi into the lock schedule, which is then deduplicated.

Pre-declared before the run: **PRIMARY** previous-year window, N = 0 (price taker): ext13 + dropped-child-aware minus ext13, daily net EUR, 7-day moving-block bootstrap 95 % CI (1000 draws, seed 0). **Check**: reference window, same contrast. Secondary: both windows, N = 0, all6 + aware minus all6, and ext13 + aware minus all6 (+ aware); N = 1,000 MW impact-aware (linear slope PROXY) ext13 + aware minus ext13; the 2025-05-10 day.

The unchanged baselines reproduce v0.24.0 / v0.22.0 exactly (previous year lock 67,930, all6 71,857, ext13 72,239; reference lock 74,295, all6 78,065, ext13 78,752).

## Results

| Window | Arm | N (MW) | Net EUR/yr | Candidates replanned | Days with a dropped child (accepted) |
|---|---|---|---|---|---|
| previous year | lock | 0 | 67,930.43 | - | - |
| previous year | all6 | 0 | 71,857.34 | - | 2 |
| previous year | all6 + aware | 0 | 71,906.11 | 9 | 1 |
| previous year | ext13 | 0 | 72,238.84 | - | 3 |
| previous year | **ext13 + aware** | 0 | **72,371.79** | 14 | 1 |
| previous year | ext13 | 1000 | 66,402.93 | - | 2 |
| previous year | ext13 + aware | 1000 | 66,402.93 | 7 | 2 |
| reference | lock | 0 | 74,294.59 | - | - |
| reference | all6 | 0 | 78,065.32 | - | 4 |
| reference | all6 + aware | 0 | 78,241.32 | 24 | 1 |
| reference | ext13 | 0 | 78,751.91 | - | 4 |
| reference | **ext13 + aware** | 0 | **78,940.61** | 46 | 1 |
| reference | ext13 | 1000 | 72,770.45 | - | 5 |
| reference | ext13 + aware | 1000 | 72,788.76 | 39 | 1 |

| Comparison | Previous year (PRIMARY window), EUR/day [95 % CI] | Reference window (check), EUR/day [95 % CI] |
|---|---|---|
| **N=0 ext13+aware - ext13** | **+0.365 [0.000, +0.980]** | **+0.518 [+0.008, +1.440]** |
| N=0 all6+aware - all6 | +0.134 [0.000, +0.392] | +0.484 [0.000, +1.397] |
| N=0 ext13+aware - all6+aware | +1.279 [+0.947, +1.697] | +1.921 [+1.468, +2.504] |
| N=0 ext13 - all6 | +1.048 [+0.457, +1.569] | +1.886 [+1.435, +2.490] |
| N=0 ext13+aware - lock | +12.20 [+9.67, +15.20] | +12.76 [+10.00, +16.25] |
| N=1000 ext13+aware - ext13 | 0.000 [0.000, 0.000] | +0.050 [-0.005, +0.129] |

Daily detail, ext13+aware - ext13 at N = 0:

* Previous year: better on 2 days, worse on 0, tied on 362. Gains: 2025-05-10 **+87.63** (362.41 -> 450.04, equal to all6 and the lock) and 2025-06-19 +45.32 (p10 replanned). After the change ext13+aware never loses a day to all6.
* Reference: better on 5 days, worse on 0, tied on 359. Gains: 2026-05-01 +156.49, 2026-06-14 +18.46, 2026-06-05 +11.69, 2026-09-05 +1.06, 2026-10-10 +1.00. On 2026-05-01 the unchanged family accepted "early" with a dropped sell child (daily net 1,024.22); the aware run replanned it and accepted the lock (1,180.71).
* all6 at N = 0: previous year better on 3 days (2025-04-05 +3.32, 2025-06-19 +45.33, 2025-08-17 +0.12), reference better on 3 days; never worse.
* 1 GW: previous year identical every day. Reference: better on 3 days, worse on 2 (2026-05-29 -0.65, 2026-10-10 -1.15), net +18.31 EUR/yr.

## Reading

The dropped-child-aware replanning **removes the 2025-05-10 failure** and never lost a day to the unchanged menu as a price taker in either window. The average gain is small, because dropped children that hurt are rare: +0.365 EUR/day on the primary previous-year window, where the bootstrap 95 % CI lower bound is exactly 0.000 (the gain sits on 2 of 364 days, so many bootstrap resamples contain neither), and +0.518 [+0.008, +1.440] on the reference window, just above zero. So the direction is consistently non-negative at N = 0, but the primary window alone does not separate it from zero at 95 %. At 1 GW the effect is nil (previous year) or negligible and not significant (reference), and two reference days are slightly worse.

Decision: keep the flag **opt-in and off by default**. It is harmless to mildly positive as a price taker and costs extra LP solves only on flagged candidates, but the evidence is a handful of days and it is not clearly useful under own price impact.

ASSUMED / limits: the candidate's own ex-ante path is a predictor of which sell children will be rejected; a child can be dropped even if its forecast was above the floor, and the flag does nothing then (previous year ext13+aware still has 1 accepted day with a dropped child). Price taker at N = 0; linear own-impact slope PROXY at 1 GW (3.31 EUR/MWh per GW previous year, 3.57 reference); no paradoxically rejected blocks; hourly blocks vs the hourly mean of 15-min prices; the exchange picks with realised prices (that is the product, not lookahead). Both windows were already inspected in v0.22.0-v0.24.0, and the failure mode was known before this design, so this is not a blind test.

Files: `xlinks_dropped_child_sim.json`, `xlinks_dropped_child_sim_daily_net.csv`, `xlinks_dropped_child_sim.png`; script `packages/simulator/scripts/run_xlinks_dropped_child_sim.py` (needs the ML fan dumps `packages/simulator/results/dumps/ml_lag1res_raw_fans.json` and `ml_lag1res_raw_fans_prev.json`, gitignored).

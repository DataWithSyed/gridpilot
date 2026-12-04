# Fill-learned bid shading on the ex-ante ML fan (v0.16.0, 2026-12-04)

**Paper trading only. No exchange connectivity, no orders. Not real-money performance.**

Script: `packages/simulator/scripts/run_anchored_bids_sim.py` (8 replays, ~5.5 min, < 0.4 GB).
Code: `gridpilot_forecast.fill_learning` (`build_shaded_anchored_curves`, `replay_day`, `FillLearner`),
`SimConfig(policy="anchored_bids", anchored_shade=<k>|"learned")`, CLI `--policy anchored_bids --anchored-shade`.

## Question

Plan item 1 remainder: can bid *placement* learned causally from realised fills beat the price-taking
lock? The cost-aware lock commits the P50 LP schedule at any clearing price. `anchored_bids` bids the
same planned MW with a fan-scaled limit:

- planned charge: buy only if the clearing price is <= P50 + k (P90 - P50)
- planned discharge: sell only if the clearing price is >= P50 - k (P50 - P10)
- k = inf is the lock (every planned MW fills); hours without planned volume are not offered.

The **pre-declared** arm is `learned`: at every 12:00 D-1 gate the `FillLearner` replays the last 60
public delivery days (realised prices published, so at most D-1) with their own stored fan, locked
plan and realised start-of-day SoC, clears each k in {0, 0.25, 0.5, 1, 2, 4, inf} against the
realised prices and picks the k with the best mean net cash (ties -> larger k). Fewer than 10 scored
days -> the lock.

ASSUMED: price-taker (a 1 MW bid does not move the SDAC price); energy left in or missing from the
battery at the end of a replayed day, relative to the lock replay, is valued at eta_discharge x the
day's median realised price.

## Harness

Same as v0.13.0-v0.15.0: 2025-11-01 -> 2026-10-30, Energy-Charts DE-LU day-ahead (CC BY 4.0), 100
warm-up days, gate 12:00 Europe/Berlin D-1, published information set, the stored ex-ante `lag1-res`
ML fans replayed (`forecast="precomputed"`), 1 MW / 2 MWh, sourced fee, wear 5 EUR/MWh (ASSUMED).
The lock reproduces **74,295 EUR**, and anchored k = inf reproduces it exactly.

## Results

| Arm | Net after wear + fee (EUR) | Market cash net of fee (EUR) | EFC | Fill share of lock throughput | Worst-5 %-days mean (EUR/day) | Loss days | Delta vs lock, EUR/day [90 % CI] |
|---|---:|---:|---:|---:|---:|---:|---|
| lock | 74,295 | 83,880 | 479.3 | 1.000 | 15.1 | 3 | - |
| anchored k = inf | 74,295 | 83,880 | 479.3 | 1.000 | 15.1 | 3 | 0.00 (identical) |
| anchored k = 0 | 27,149 | 29,425 | 113.8 | 0.237 | -184.9 | 49 | -149.60 [-173.03, -126.45] |
| anchored k = 0.5 | 48,650 | 53,878 | 261.4 | 0.545 | -153.9 | 37 | -82.42 [-97.57, -66.13] |
| anchored k = 1 | 62,631 | 70,211 | 379.0 | 0.791 | -67.3 | 21 | -37.55 [-47.66, -26.75] |
| anchored k = 2 | 72,939 | 81,992 | 452.7 | 0.945 | 1.9 | 6 | -5.19 [-8.07, -2.36] |
| anchored k = 4 | 74,193 | 83,607 | 470.7 | 0.982 | 8.6 | 5 | -0.75 [-2.30, 0.59] |
| **anchored learned (pre-declared)** | **74,305** | 83,880 | 478.7 | 0.999 | 15.1 | 3 | **-0.0001 [-0.0003, 0.0000]** |

Delta = mean daily market cash net of fee (7-day block bootstrap, 400 draws). The PF oracle is
83,463 EUR net in every arm.

![anchored bids](anchored_bids_sim.png)

## Reading

- **Negative result: limiting the planned volume never beats the price-taking lock.** Net falls
  monotonically as the limit tightens (k 4 -> 0: -0.75 to -149.6 EUR/day), and so does the tail
  (worst-5 %-days mean 15.1 -> -184.9 EUR/day).
- Why: the LP's value is the *spread* between its charge and discharge hours, while the forecast
  errors move whole days up or down together. A per-hour test of "price better than my forecast"
  fills the charge on a low-price day but then skips the discharge on the same day (its price is
  also below the forecast), and vice versa. Pairs get broken, and the battery ends up buying without
  selling (k = 0: 49 loss days).
- The pre-declared learner sees this in its own replays: it chose k = inf on 241 days, k = 4 on 97 and
  k = 2 on 25 (10 lock-fallback days at the start). On the days it shaded, the limits never bound in
  a way that changed market cash (83,880 EUR in both arms); it ends +10 EUR over the year only through
  0.1 % less throughput (wear). That is a tie with the lock, not an improvement.
- The lock stays the default DA policy. A spread-aware placement (limits on the charge/discharge
  price *difference*, e.g. block or linked orders) would be the next thing to test. A per-hour limit
  on the price level is the wrong instrument for a storage schedule.

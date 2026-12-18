# Price-impact slope by residual-load bucket (v0.21.0)

**Paper trading only. No orders, no exchange connectivity.** Run 2026-12-18 with `packages/simulator/scripts/run_bucket_impact_sim.py` (10 replays, 391 s).

## Why

v0.19.0 and v0.20.0 charged the unit's own price impact with one linear PROXY slope, 3.57 EUR/MWh per GW, estimated before the simulation window. The merit-order curve is not a straight line, so the slope may depend on where the system sits on it. This study lets the slope differ across five equal-count buckets (quintiles) of the TSO day-ahead residual-load forecast. The other plan option, intraday re-optimisation, was not used because public intraday prices are not available (see `docs/INTRADAY.md`).

## Method

- `bucket_edges`, `assign_bucket`, `bucket_slopes`, `hourly_impact_series` in `gridpilot_forecast.price_impact`. The bucket edges are the pre-window quintiles of the residual-load forecast (2023-01-01 to 2025-10-31). Within each bucket the slope is the within-day OLS slope of price on the residual-load forecast, the same demeaning as `within_day_slope`.
- Each hour gets k_t = slope(bucket of its residual-load forecast) x fleet MW. The forecast is published before the day-ahead auction, so k_t uses nothing published after gate closure. A missing forecast gets the mean bucket slope.
- `SimConfig.price_impact_series` replaces the scalar k everywhere: settlement, Exclusive Links clearing and impact-aware planning. The cost-aware LP accepts a per-hour k sequence. A constant series reproduces the scalar (tested). Defaults are unchanged.
- Same harness as v0.20.0: 2025-11-01 to 2026-10-30, ML lag1-res fans, impact-aware planning for the lock and Exclusive Links (all6, m = 1), sourced fee, wear 5 EUR/MWh ASSUMED. Fleets 1,000 and 2,000 MW, plus the N = 0 price-taker baseline.
- Pre-declared at 1,000 MW: (a) lock bucket - lock linear; (b) xlinks bucket - lock bucket. Daily-net 7-day block bootstrap, 400 draws, 90 % CI.

## Bucket slopes (PROXY, EUR/MWh per GW)

| Residual-load quintile | Q1 (low) | Q2 | Q3 | Q4 | Q5 (high) | pooled linear |
|---|---|---|---|---|---|---|
| Pre-window (used) | 3.68 | 3.17 | 3.33 | 3.14 | 4.07 | 3.57 |
| Simulation window (check only) | 4.25 | 3.36 | 3.73 | 3.43 | 4.39 | 4.00 |

Edges: 17,639 / 26,591 / 33,852 / 41,588 MW. The slope is U-shaped: steepest at the lowest and highest residual load, flatter in the middle. The shape repeats in the simulation window, but every bucket slope is higher there (level drift, as for the linear slope 3.57 -> 4.00). The non-linearity is modest: bucket slopes span 3.14 to 4.07, about -12 % to +14 % around the linear value. Within-day R2 0.700 (bucket) vs 0.693 (linear).

## Results (net per 1 MW / 2 MWh unit after fee and wear, EUR over the window)

| Fleet MW | Lock linear | Lock bucket | Xlinks linear | Xlinks bucket |
|---|---|---|---|---|
| 0 (price taker) | 74,295 | (same) | 78,065 | (same) |
| 1,000 | 68,489 | 68,390 | 71,841 | 71,697 |
| 2,000 | 64,143 | 63,905 | 66,983 | 66,713 |

| Fleet MW | (a) lock bucket - linear, EUR/day | (b) xlinks bucket - lock bucket, EUR/day | xlinks bucket - linear, EUR/day | xlinks linear - lock linear, EUR/day |
|---|---|---|---|---|
| **1,000 (pre-declared)** | **-0.27 [-0.44, -0.10]** | **+9.08 [+7.02, +11.01]** | -0.40 [-0.53, -0.26] | +9.21 [+7.06, +11.32] |
| 2,000 | -0.65 [-0.87, -0.45] | +7.72 [+6.02, +9.11] | -0.74 [-0.96, -0.51] | +7.80 [+5.99, +9.20] |

## Reading

- (a) The bucket slope lowers the lock's net slightly but significantly: -0.27 EUR/day at 1 GW (-0.1 %), -0.65 at 2 GW. The unit trades mostly in hours of low residual load (charging when prices are low) and high residual load (discharging when prices are high), which are the steeper buckets, so its own impact costs a bit more (own impact cost 4,658 -> 4,683 EUR at 1 GW).
- (b) The Exclusive Links edge survives: +9.08 EUR/day at 1 GW, against +9.21 with the linear slope. The conclusion of v0.20.0 does not depend on the linear-slope assumption.
- Caveats: the slope is a PROXY from a regression of prices on the residual-load forecast, not a measured market impact of this unit. Impact is linear within each bucket and quadratic in own volume. No order-book depth, no cross-hour impact.

Files: `bucket_impact_sim.json`, `bucket_impact_sim_daily_net.csv`, `bucket_impact_sim.png`. Data: Energy-Charts / SMARD, CC BY 4.0.

![Bucket impact](bucket_impact_sim.png)

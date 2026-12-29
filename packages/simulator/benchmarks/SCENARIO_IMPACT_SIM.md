# Joint price-and-impact scenario LP (v0.28.0, run 2026-12-29)

**Paper trading only.** No orders, no exchange connectivity. These are simulated historical results, not real-money performance.

## Method

Module `gridpilot_forecast.scenario_impact_lp`. The battery commits before gate closure (12:00 Europe/Berlin, D−1) to one firm hourly schedule.
Each scenario combines today's cached ex-ante ML (lag1-res) P50 forecast with the forecast errors of an earlier delivery day,
mapped by Berlin clock hour, and pairs them with that same earlier day's **PROXY** impact slope.
Twenty equally spaced days are selected from the previous 60 calendar days. All scenario days precede the delivery day.
The earlier window's forecasts supply the history at the start of each window.

The daily impact slope is the within-day OLS regression of DE-LU day-ahead price on the TSO residual-load forecast, clipped at zero.
Fleet impact is slope × fleet MW, and the cash loss is that coefficient × net position² per hour.
The LP represents this quadratic cost with four linear segments per direction and hour.

Objective: 0.5 × expected net value + 0.5 × the mean net value of the worst 10 % of scenarios.
Risk weight and tail level were fixed before the run.

| Arm | Planning inputs |
|---|---|
| P50, fixed impact | P50 forecast; pooled impact slope estimated on all data before the window |
| Risk-neutral scenarios | Mean of the price scenarios and mean of their impact slopes; exactly equivalent to the risk-neutral joint LP |
| CVaR, price scenarios | Price scenarios; every scenario gets the mean impact slope of those scenarios |
| CVaR, joint price + impact | Price scenarios paired with each past day's impact slope |

## Setup

- W2: 2024-11-02 to 2025-10-30; W3: 2025-11-02 to 2026-10-30. 363 days each with a non-empty forecast in the stored dumps.
- Fixed pre-window slopes: W2 3.31, W3 3.57 EUR/MWh per GW.
- Battery: 1 MW / 2 MWh, efficiencies 0.95 each way, SoC 5–95 %. Each day starts and ends at 50 % SoC.
  This differs from the earlier simulator runs, which carry energy across days, so totals are not directly comparable.
- Costs ([fees](../../../docs/fees.md)): ECC day-ahead clearing 0.015 EUR/MWh (EPEX trading fee omitted, a lower bound), slippage 0, **ASSUMED** wear 5 EUR/MWh throughput.
- Data: Energy-Charts / SMARD, DE-LU, CC BY 4.0.
- Settlement: **fixed** uses the pre-window slope for every day. **Daily proxy** (stress check) uses the slope computed from that delivery day's prices;
  it is ex-post and never used for planning. On 2026-10-24 the residual-load data are missing, so the non-zero-fleet daily-proxy totals for W3 omit that day.

## Results

Pre-declared primary comparison: W2, 1,000 MW, fixed impact, joint CVaR minus P50 fixed impact:
**−7.32 EUR/day [90 % CI −9.86, −4.27]**.

| Window | Fleet MW | Arm | Net fixed EUR | Net daily proxy EUR | Loss days | Worst 10 % days EUR/day | EFC |
|---|---:|---|---:|---:|---:|---:|---:|
| W2 | 0 | P50, fixed impact | 62,897 | 62,897 | 12 | 1.92 | 557.8 |
| W2 | 0 | Risk-neutral scenarios | 63,886 | 63,886 | 11 | 5.20 | 575.4 |
| W2 | 0 | CVaR, price scenarios | 60,270 | 60,270 | 9 | 3.42 | 531.6 |
| W2 | 0 | CVaR, joint price + impact | 60,270 | 60,270 | 9 | 3.42 | 531.6 |
| W2 | 1,000 | P50, fixed impact | 56,480 | 55,415 | 19 | -6.98 | 506.0 |
| W2 | 1,000 | Risk-neutral scenarios | 57,762 | 56,646 | 19 | -5.31 | 524.1 |
| W2 | 1,000 | CVaR, price scenarios | 53,684 | 52,724 | 14 | -5.72 | 460.7 |
| W2 | 1,000 | CVaR, joint price + impact | 53,823 | 52,846 | 15 | -6.17 | 467.1 |
| W2 | 2,000 | P50, fixed impact | 51,071 | 49,235 | 27 | -12.58 | 456.4 |
| W2 | 2,000 | Risk-neutral scenarios | 52,328 | 50,578 | 27 | -12.84 | 478.8 |
| W2 | 2,000 | CVaR, price scenarios | 48,785 | 47,306 | 22 | -10.33 | 418.9 |
| W2 | 2,000 | CVaR, joint price + impact | 48,771 | 47,231 | 23 | -11.49 | 425.9 |
| W3 | 0 | P50, fixed impact | 67,624 | 67,624 | 11 | 1.75 | 494.8 |
| W3 | 0 | Risk-neutral scenarios | 68,248 | 68,248 | 11 | 2.77 | 525.8 |
| W3 | 0 | CVaR, price scenarios | 66,243 | 66,243 | 10 | 1.06 | 477.2 |
| W3 | 0 | CVaR, joint price + impact | 66,243 | 66,243 | 10 | 1.06 | 477.2 |
| W3 | 1,000 | P50, fixed impact | 60,830 | 60,194 | 24 | -5.57 | 438.8 |
| W3 | 1,000 | Risk-neutral scenarios | 62,198 | 61,548 | 22 | -5.60 | 472.4 |
| W3 | 1,000 | CVaR, price scenarios | 60,025 | 59,387 | 23 | -5.65 | 424.7 |
| W3 | 1,000 | CVaR, joint price + impact | 60,176 | 59,520 | 21 | -5.32 | 429.3 |
| W3 | 2,000 | P50, fixed impact | 55,597 | 54,615 | 29 | -8.73 | 398.4 |
| W3 | 2,000 | Risk-neutral scenarios | 57,256 | 56,226 | 36 | -13.09 | 437.4 |
| W3 | 2,000 | CVaR, price scenarios | 54,762 | 53,780 | 29 | -8.03 | 388.8 |
| W3 | 2,000 | CVaR, joint price + impact | 54,836 | 53,822 | 30 | -8.79 | 394.6 |


### Differences under fixed-impact settlement

7-day moving-block bootstrap, 400 draws, 90 % intervals, seed 0. Only the W2 comparison at 1,000 MW of joint CVaR against P50 fixed impact was primary.

| Window | Fleet MW | Difference | EUR/day | 90 % CI |
|---|---:|---|---:|---:|
| W2 | 0 | Risk-neutral scenarios − P50, fixed impact | +2.72 | [+1.02, +5.13] |
| W2 | 0 | CVaR, joint price + impact − P50, fixed impact | -7.24 | [-10.42, -3.06] |
| W2 | 0 | CVaR, joint price + impact − Risk-neutral scenarios | -9.96 | [-12.75, -6.60] |
| W2 | 0 | CVaR, joint price + impact − CVaR, price scenarios | +0.00 | [+0.00, +0.00] |
| W2 | 1,000 | Risk-neutral scenarios − P50, fixed impact | +3.53 | [+1.62, +6.13] |
| W2 | 1,000 | CVaR, joint price + impact − P50, fixed impact | -7.32 | [-9.86, -4.27] |
| W2 | 1,000 | CVaR, joint price + impact − Risk-neutral scenarios | -10.85 | [-14.13, -7.54] |
| W2 | 1,000 | CVaR, joint price + impact − CVaR, price scenarios | +0.38 | [+0.03, +0.78] |
| W2 | 2,000 | Risk-neutral scenarios − P50, fixed impact | +3.46 | [+1.54, +6.22] |
| W2 | 2,000 | CVaR, joint price + impact − P50, fixed impact | -6.34 | [-8.50, -3.39] |
| W2 | 2,000 | CVaR, joint price + impact − Risk-neutral scenarios | -9.80 | [-12.58, -7.03] |
| W2 | 2,000 | CVaR, joint price + impact − CVaR, price scenarios | -0.04 | [-0.61, +0.59] |
| W3 | 0 | Risk-neutral scenarios − P50, fixed impact | +1.72 | [-0.34, +4.10] |
| W3 | 0 | CVaR, joint price + impact − P50, fixed impact | -3.81 | [-6.09, -1.07] |
| W3 | 0 | CVaR, joint price + impact − Risk-neutral scenarios | -5.52 | [-7.76, -3.13] |
| W3 | 0 | CVaR, joint price + impact − CVaR, price scenarios | +0.00 | [+0.00, +0.00] |
| W3 | 1,000 | Risk-neutral scenarios − P50, fixed impact | +3.77 | [+1.32, +6.41] |
| W3 | 1,000 | CVaR, joint price + impact − P50, fixed impact | -1.80 | [-3.65, +0.63] |
| W3 | 1,000 | CVaR, joint price + impact − Risk-neutral scenarios | -5.57 | [-7.91, -3.20] |
| W3 | 1,000 | CVaR, joint price + impact − CVaR, price scenarios | +0.42 | [+0.08, +0.80] |
| W3 | 2,000 | Risk-neutral scenarios − P50, fixed impact | +4.57 | [+2.20, +7.83] |
| W3 | 2,000 | CVaR, joint price + impact − P50, fixed impact | -2.10 | [-3.40, -0.21] |
| W3 | 2,000 | CVaR, joint price + impact − Risk-neutral scenarios | -6.67 | [-9.77, -4.07] |
| W3 | 2,000 | CVaR, joint price + impact − CVaR, price scenarios | +0.20 | [-0.23, +0.67] |


![Joint scenario LP results](scenario_impact_sim.png)

## Reading

The risk-averse joint LP earns less than both the P50 baseline and the risk-neutral scenario LP in every window and fleet size.
It reduces the number of losing days in most cases but does not consistently improve the worst-day tail.
At W2 and 1,000 MW, loss days fall from 19 (P50) to 15, while the mean of the worst 10 % of days changes only from −6.98 to −6.17 EUR/day.

The risk-neutral scenario LP, a secondary comparison, earns the most in all six window/fleet combinations.
At W2 and 1,000 MW it gains +3.53 [+1.63, +6.13] EUR/day over P50 fixed impact; at W3 and 1,000 MW, +3.77 [+1.33, +6.41].
Part of that comparison also reflects its use of the recent mean impact slope instead of the fixed pre-window slope.

Preserving the pairing between price errors and impact slopes adds at most a small amount over CVaR with the mean impact.
Default simulation behaviour is unchanged; the new module is a separate, optional study.

All schedules respect energy bounds and end each day at the starting energy. No hour charges and discharges simultaneously.

## Limitations

- Impact slopes are reduced-form proxies, not measured order-book impact. Daily slopes are noisy.
- The cached residual-load forecasts are the latest revisions, as in earlier GridPilot studies.
- Firm schedules execute regardless of the clearing price; limit-order cancellation is not modelled.
- Only one risk weight (0.5) and one tail level (10 %) were evaluated.

## Reproduce

`python packages/simulator/scripts/run_scenario_impact_sim.py`

Requires the cached price data and ML forecast dumps used by the other simulator benchmarks.
Set `PYTHONPATH` to the `packages/*/src` directories if the packages are not installed.
Tests: `packages/forecast/tests/test_scenario_impact_lp.py`.

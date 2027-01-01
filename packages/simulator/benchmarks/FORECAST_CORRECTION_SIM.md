# Forecast correction in the main simulator (v0.30.0)

Paper trading only; historical simulation, not real-money performance.

Data: Energy-Charts / SMARD DE-LU day-ahead prices, CC BY 4.0. ML fans: lag1-res, as in v0.13.0 onward.
Costs per MWh of throughput: 0.015 EUR ECC clearing fee (lower bound; see packages/backtest/src/gridpilot_backtest/fees.py), 0.00 EUR slippage and 5.00 EUR ASSUMED wear. The battery carries its state of charge across days.

## Net value (EUR)

| window | lock | lock_hourly | lock_shape | lock_level | ext13 | ext13_hourly |
|---|---:|---:|---:|---:|---:|---:|
| w1_2023_24 | 50,712 | 51,297 | 51,253 | 50,718 | 54,461 | 54,664 |
| w2_2024_25 | 67,930 | 69,136 | 69,155 | 67,925 | 72,239 | 72,832 |
| w3_2025_26 | 74,295 | 74,760 | 74,767 | 74,256 | 78,752 | 79,098 |

## Paired differences, EUR/day [95 % CI]

| window | lock_hourly_minus_lock | lock_shape_minus_lock | lock_level_minus_lock | ext13_hourly_minus_ext13 |
|---|---:|---:|---:|---:|
| w1_2023_24 | +1.60 [-0.18, +3.23] | +1.48 [-0.29, +3.07] | +0.02 [-0.01, +0.06] | +0.56 [-0.68, +2.04] |
| w2_2024_25 | +3.31 [+1.25, +6.22] | +3.36 [+1.27, +6.27] | -0.02 [-0.29, +0.27] | +1.63 [-0.22, +4.55] |
| w3_2025_26 | +1.28 [-0.31, +3.05] | +1.30 [-0.29, +3.12] | -0.11 [-0.28, +0.04] | +0.95 [-0.62, +2.69] |
| pooled | +2.06 [+0.99, +3.20] | +2.05 [+0.96, +3.18] | -0.03 [-0.15, +0.08] | +1.04 [+0.06, +2.23] |

## Forecast diagnostics (lock arms)

| window | arm | MAE EUR/MWh | mean daily spread | actual mean daily spread | corrected days |
|---|---|---:|---:|---:|---:|
| w1_2023_24 | lock | 20.07 | 86.97 | 103.32 | 0 |
| w1_2023_24 | lock_hourly | 20.29 | 98.57 | 103.32 | 354 |
| w1_2023_24 | lock_shape | 20.18 | 98.57 | 103.32 | 354 |
| w1_2023_24 | lock_level | 20.24 | 86.97 | 103.32 | 354 |
| w2_2024_25 | lock | 23.01 | 104.19 | 132.37 | 0 |
| w2_2024_25 | lock_hourly | 24.04 | 127.14 | 132.37 | 363 |
| w2_2024_25 | lock_shape | 23.72 | 127.14 | 132.37 | 363 |
| w2_2024_25 | lock_level | 23.53 | 104.19 | 132.37 | 363 |
| w3_2025_26 | lock | 26.72 | 119.40 | 144.45 | 0 |
| w3_2025_26 | lock_hourly | 26.79 | 141.60 | 144.45 | 363 |
| w3_2025_26 | lock_shape | 27.12 | 141.60 | 144.45 | 363 |
| w3_2025_26 | lock_level | 26.50 | 119.40 | 144.45 | 363 |

W1 cold-starts the correction; W2 and W3 use the previous window's forecasts as warm-up.
7-day moving-block bootstrap, 1,000 draws, seed 0; pooled intervals resample within each window.

![cumulative differences](forecast_correction_sim.png)

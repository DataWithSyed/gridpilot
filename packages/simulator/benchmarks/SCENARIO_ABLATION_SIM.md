# Risk-neutral scenario LP ablation (v0.29.0)

**Paper trading only.** No orders, no exchange connectivity. Simulated historical results, not real-money performance.

## Question

The v0.28.0 risk-neutral scenario LP beat the P50 impact-aware baseline. It changed two planning inputs at once:
a causal forecast-bias correction (mean past error of the ex-ante ML P50 by Berlin clock hour over 20 of the previous 60 days)
and a recent impact slope (mean of those days' daily **PROXY** slopes). Which one carries the gain?

| Arm | Price path | Impact slope |
|---|---|---|
| p50_fixed | P50 | fixed pre-window |
| bias_level | P50 + mean past error (one number per day) | fixed |
| bias_hourly | P50 + mean past error by clock hour | fixed |
| slope_recent | P50 | mean recent daily slope |
| neutral | P50 + hourly error | recent (= v0.28.0 risk-neutral arm) |

Data, battery (1 MW / 2 MWh, day-cyclic at 50 % SoC), costs (ECC clearing 0.015 EUR/MWh, **ASSUMED** wear 5 EUR/MWh), windows
and settlement are unchanged from [SCENARIO_IMPACT_SIM.md](SCENARIO_IMPACT_SIM.md). All arms are deterministic LPs.

## Pre-declared primary result

W2 (2024-11-01 to 2025-10-30), 1,000 MW, fixed-impact settlement, bias_hourly - p50_fixed: **+3.47 [+1.56, +6.09] EUR/day** (90 % CI).

## Net value per 1 MW unit (EUR, fixed-impact settlement)

| Window | Fleet MW | p50_fixed | bias_level | bias_hourly | slope_recent | neutral |
|---|---:|---:|---:|---:|---:|---:|
| W2 | 0 | 62,897 | 62,911 | 63,886 | 62,897 | 63,886 |
| W2 | 1,000 | 56,480 | 56,493 | 57,741 | 56,408 | 57,762 |
| W2 | 2,000 | 51,071 | 51,066 | 52,341 | 50,800 | 52,328 |
| W3 | 0 | 67,624 | 67,640 | 68,248 | 67,624 | 68,248 |
| W3 | 1,000 | 60,830 | 60,780 | 62,175 | 60,710 | 62,198 |
| W3 | 2,000 | 55,597 | 55,535 | 57,298 | 55,236 | 57,256 |

## Differences (EUR/day, 90 % CI, fixed-impact settlement)

| Window | Fleet MW | bias_hourly - p50_fixed | bias_level - p50_fixed | slope_recent - p50_fixed | neutral - p50_fixed | neutral - bias_hourly | bias_hourly - bias_level |
|---|---:|---:|---:|---:|---:|---:|---:|
| W2 | 0 | +2.72 [+1.02, +5.13] | +0.04 [-0.22, +0.29] | +0.00 [+0.00, +0.00] | +2.72 [+1.02, +5.13] | +0.00 [+0.00, +0.00] | +2.69 [+1.18, +5.07] |
| W2 | 1,000 | +3.47 [+1.56, +6.09] | +0.04 [-0.10, +0.17] | -0.20 [-0.49, +0.04] | +3.53 [+1.62, +6.13] | +0.06 [-0.14, +0.23] | +3.44 [+1.56, +6.03] |
| W2 | 2,000 | +3.50 [+1.34, +6.37] | -0.01 [-0.35, +0.25] | -0.75 [-1.56, -0.10] | +3.46 [+1.54, +6.22] | -0.04 [-0.53, +0.41] | +3.51 [+1.27, +6.45] |
| W3 | 0 | +1.72 [-0.34, +4.10] | +0.04 [-0.18, +0.28] | +0.00 [+0.00, +0.00] | +1.72 [-0.34, +4.10] | +0.00 [+0.00, +0.00] | +1.67 [-0.32, +4.11] |
| W3 | 1,000 | +3.70 [+1.38, +6.38] | -0.14 [-0.31, +0.01] | -0.33 [-0.99, +0.07] | +3.77 [+1.32, +6.41] | +0.06 [-0.14, +0.27] | +3.84 [+1.39, +6.49] |
| W3 | 2,000 | +4.69 [+2.20, +8.11] | -0.17 [-0.38, +0.08] | -0.99 [-1.69, -0.30] | +4.57 [+2.20, +7.83] | -0.11 [-0.64, +0.51] | +4.86 [+2.36, +8.27] |

## Forecast bias

| Window | Days | Mean level correction EUR/MWh | Mean realised P50 error | Corr(correction, error) | MAE P50 | MAE level-corrected | MAE hourly-corrected | Daily spread P50 / hourly-corrected / actual | Recent slope | Fixed slope |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| W2 | 363 | +1.97 | +1.47 | 0.043 | 23.02 | 23.75 | 24.33 | 104.2 / 127.7 / 132.4 | 3.96 | 3.31 |
| W3 | 363 | +3.47 | +3.78 | 0.030 | 26.71 | 26.76 | 27.24 | 119.4 / 142.0 / 144.4 | 3.64 | 3.57 |

Prices, errors and spreads in EUR/MWh; spread = daily max minus min. Slopes in EUR/MWh per GW.

## Checks

- Max energy violation 1.14e-15 MWh.
- Reproduction of v0.28.0 daily net values: {"p50_fixed": {"days": 2178, "max_abs_diff_eur": 4.9999999998107114e-05}, "neutral": {"days": 2178, "max_abs_diff_eur": 4.9999999998107114e-05}}.

Data: Energy-Charts / SMARD, DE-LU, CC BY 4.0. Impact slopes are a PROXY (within-day regression of price on the TSO residual-load forecast).

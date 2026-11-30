# Fundamentals vintage test of the ML gate-closure path (paper only)

Window 2025-11-01 → 2026-10-30 23:00, 100 warm-up days, published D-1 info set, cost-aware LP locked at 12:00 D-1, fee 0.015 €/MWh (sourced), wear 5 €/MWh (ASSUMED), 1 MW / 2 MWh.

| Vintage | Net after wear + fee (€) | % of PF | EFC | P50 MAE (€/MWh) | P10-P90 coverage |
|---|---|---|---|---|---|
| `latest` | 79,130 | 94.8 % | 475.4 | 16.62 | 0.710 |
| `lag1-res` | 74,295 | 89.0 % | 479.3 | 26.72 | 0.748 |
| `lag1-all` | 72,556 | 86.9 % | 489.8 | 26.63 | 0.741 |
| `none` | 74,475 | 89.2 % | 475.3 | 25.08 | 0.744 |

Daily market-cash differences (7-day block bootstrap, 400 draws, 90 % CI):
- lag1-res minus latest: -13.07 €/day [-16.13, -10.23]
- lag1-all minus latest: -17.27 €/day [-22.07, -12.89]
- none minus latest: -12.79 €/day [-15.86, -9.87]
- lag1-res minus none: -0.28 €/day [-2.77, 2.51]
- lag1-all minus none: -4.48 €/day [-7.64, -1.51]

![vintages](fund_vintage_sim.png)

Paper trading only. No exchange connectivity, no orders.

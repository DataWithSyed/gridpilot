# Fan calibration vs paper P&L on the ex-ante ML gate-closure path (paper only)

Window 2025-11-01 → 2026-10-30 23:00, 100 warm-up days, published D-1 info set, ML fan with lag1-res fundamentals (strictly ex-ante, v0.13.0), replayed for every arm; fee 0.015 €/MWh (sourced), wear 5 €/MWh (ASSUMED), 1 MW / 2 MWh.
ML reference run: 74,295 € net (v0.13.0 published 74,295).

| Arm | Net after wear + fee (€) | % of PF | EFC | Coverage | Below P10 | Above P90 | Width (€/MWh) | Pinball P10 | Pinball P90 |
|---|---|---|---|---|---|---|---|---|---|
| `cost_aware|raw` | 74,295 | 89.0 % | 479.3 | 0.748 | 0.104 | 0.147 | 75.9 | 7.67 | 6.78 |
| `quantile_bids|raw` | 5,719 | 6.9 % | 172.8 | 0.748 | 0.104 | 0.147 | 75.9 | 7.67 | 6.78 |
| `water_value_bids|raw` | 36,495 | 43.7 % | 270.4 | 0.748 | 0.104 | 0.147 | 75.9 | 7.67 | 6.78 |
| `cost_aware|qt24` | 74,295 | 89.0 % | 479.3 | 0.793 | 0.105 | 0.102 | 88.6 | 7.52 | 6.66 |
| `cost_aware|qt48` | 74,295 | 89.0 % | 479.3 | 0.794 | 0.104 | 0.102 | 91.6 | 7.58 | 6.83 |
| `cost_aware|qt120` | 74,295 | 89.0 % | 479.3 | 0.796 | 0.103 | 0.102 | 106.0 | 7.80 | 7.58 |
| `quantile_bids|qt24` | 5,654 | 6.8 % | 173.6 | 0.793 | 0.105 | 0.102 | 88.6 | 7.52 | 6.66 |
| `quantile_bids|qt48` | 5,624 | 6.7 % | 174.2 | 0.794 | 0.104 | 0.102 | 91.6 | 7.58 | 6.83 |
| `quantile_bids|qt120` | 5,365 | 6.4 % | 176.2 | 0.796 | 0.103 | 0.102 | 106.0 | 7.80 | 7.58 |
| `water_value_bids|qt24` | 36,020 | 43.2 % | 272.6 | 0.793 | 0.105 | 0.102 | 88.6 | 7.52 | 6.66 |
| `water_value_bids|qt48` | 35,976 | 43.1 % | 274.9 | 0.794 | 0.104 | 0.102 | 91.6 | 7.58 | 6.83 |
| `water_value_bids|qt120` | 35,623 | 42.7 % | 272.9 | 0.796 | 0.103 | 0.102 | 106.0 | 7.80 | 7.58 |

Daily market-cash differences (7-day block bootstrap, 400 draws, 90 % CI):
- cost_aware|qt24 minus cost_aware|raw: +0.00 €/day [0.00, 0.00]
- cost_aware|qt48 minus cost_aware|raw: +0.00 €/day [0.00, 0.00]
- cost_aware|qt120 minus cost_aware|raw: +0.00 €/day [0.00, 0.00]
- quantile_bids|qt24 minus quantile_bids|raw: -0.13 €/day [-1.13, 0.72]
- quantile_bids|qt48 minus quantile_bids|raw: -0.18 €/day [-1.40, 0.86]
- quantile_bids|qt120 minus quantile_bids|raw: -0.78 €/day [-2.55, 0.79]
- water_value_bids|qt24 minus water_value_bids|raw: -1.18 €/day [-3.00, 0.68]
- water_value_bids|qt48 minus water_value_bids|raw: -1.18 €/day [-3.32, 1.02]
- water_value_bids|qt120 minus water_value_bids|raw: -2.26 €/day [-4.90, 0.26]
- quantile_bids|qt48 minus cost_aware|raw: -205.42 €/day [-230.97, -178.69]
- water_value_bids|qt48 minus cost_aware|raw: -116.50 €/day [-134.69, -96.77]

![calibration](fan_calibration_sim.png)

Paper trading only. No exchange connectivity, no orders.

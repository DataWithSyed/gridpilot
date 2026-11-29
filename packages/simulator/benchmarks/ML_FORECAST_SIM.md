# ML forecaster in the tick-by-tick paper simulator (paper only)

Window 2025-11-01 → 2026-10-30 23:00, Energy-Charts DE-LU day-ahead (CC BY 4.0), 100 warm-up days visible to the forecaster only. Cost-aware LP locked at gate closure 12:00 Europe/Berlin on D-1, D+1 planned from the projected midnight SoC. Sourced fee 0.015 €/MWh; wear 5 €/MWh (ASSUMED preset). 1 MW / 2 MWh.

| Arm | Forecast | Info set | Warm-up days | Net after wear + fee (€) | % of PF oracle | Market cash net of fee (€) | EFC | P50 MAE (€/MWh) | P10-P90 coverage | Mean width (€/MWh) |
|---|---|---|---|---|---|---|---|---|---|---|
| `rolling90|strict` | rolling90 | strict | 100 | 60,183 | 72.1 % | 69,303 | 456.0 | 35.43 | 0.690 | 89.2 |
| `rolling90|published` | rolling90 | published | 100 | 60,371 | 72.3 % | 69,491 | 456.0 | 35.31 | 0.692 | 89.3 |
| `ml|published` | ml | published | 100 | 79,130 | 94.8 % | 88,638 | 475.4 | 16.62 | 0.710 | 46.6 |
| `ml|published|no-warmup` | ml | published | 0 | 79,486 | 95.2 % | 88,903 | 470.8 | 17.26 | 0.745 | 54.4 |

Perfect-foresight oracle (net, labelled, uses look-ahead): 83,463 €.
Batch ML reference: 65,473 € net (re-solves every hour of D with the realised current-hour price pinned; not a gate-closure lock). Gap batch − simulator ML: -13,657 €.

Daily market-cash differences (7-day block bootstrap, 400 draws, 90 % CI):
- rolling90|published minus rolling90|strict: +0.52 €/day [0.07, 1.09]
- ml|published minus rolling90|published: +52.60 €/day [41.45, 64.47]
- ml|published minus rolling90|strict: +53.12 €/day [42.14, 64.92]
- ml|published minus ml|published|no-warmup: -0.73 €/day [-2.41, 0.32]

![equity](ml_forecast_sim.png)

Paper trading only. No exchange connectivity, no orders. Not real-money performance.

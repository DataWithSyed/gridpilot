# Warranty EFC budgets in the tick-by-tick paper simulator (paper only)

Window 2025-11-01 → 2026-10-30 23:00, Energy-Charts DE-LU day-ahead (CC BY 4.0), 100 warm-up days visible to the forecaster only. Forecast: rolling 90-day hour-of-day quantiles (causal). Gate closure 12:00 Europe/Berlin D-1. Cash: market cash net of sourced fee 0.015 €/MWh; wear not deducted (comparable with the batch backtests). ASSUMED warranty 365 units/yr, ≤ 2/day; shadow λ_max 5, bank ref 30.

| Arm | Wear €/MWh | Budget | Basis | Market cash net of fee (€) | EFC | Discharge / nameplate | Max EFC/day | Net after wear + fee (€) |
|---|---|---|---|---|---|---|---|---|
| `wear5|none` | 5 | none | efc | 69,303 | 456.0 | 432.8 | 1.80 | 60,183 |
| `wear5|bank` | 5 | bank | efc | 66,832 | 362.3 | 343.9 | 1.80 | 59,587 |
| `wear5|shadow5` | 5 | shadow | efc | 65,072 | 345.0 | 327.5 | 1.80 | 58,173 |
| `phys|none` | 1.63 | none | efc | 72,728 | 558.9 | 530.5 | 1.80 | 69,084 |
| `phys|bank` | 1.63 | bank | efc | 65,813 | 363.0 | 344.6 | 1.80 | 63,446 |
| `phys|shadow5` | 1.63 | shadow | efc | 66,815 | 362.8 | 344.4 | 1.80 | 64,450 |
| `phys|bank|nameplate` | 1.63 | bank | nameplate_discharge | 66,602 | 382.4 | 363.0 | 1.80 | 64,108 |

Perfect-foresight oracle (gross, labelled, uses look-ahead): 93,332 € at wear 5.
Batch backtest references (same year, forecast and fees; cash net of fee, SoH 1.0): wear 5 uncapped 69,535 € (457.8 EFC; 60,379 € after the wear charge), wear 1.63 uncapped 73,051 € (561.1 EFC), bank 66,198 €, shadow 5 67,261 €, bank on the nameplate basis 67,017 €.

Daily cash differences (7-day block bootstrap, 400 draws, 90 % CI):
- wear5|bank minus wear5|none: -6.79 €/day [-11.50, -2.71]
- wear5|shadow5 minus wear5|bank: -4.84 €/day [-8.90, -1.07]
- phys|bank minus wear5|none: -9.59 €/day [-15.06, -2.27]
- phys|shadow5 minus phys|bank: +2.75 €/day [-2.13, 6.21]
- phys|bank|nameplate minus phys|bank: +2.17 €/day [1.26, 2.87]

Paper trading only. No exchange connectivity, no orders. Not real-money performance.

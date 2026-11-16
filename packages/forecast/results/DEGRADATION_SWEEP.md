# Degradation-aware dispatch: wear-addend sweep with SoH feedback (paper only)

Window 2025-11-01 → 2026-10-30 (364 days, 8736 h). Policy: locked cost-aware LP on causal 90-day hour-of-day climatology P50 (published 'schedule'), settled at realised DA.
Cash: market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear is NOT deducted (it appears as lost capacity). Battery 1 MW / 2 MWh. Cabinet replacement value 178.5 €/kWh (NREL 2025 update, 2026 mid; ECB 2024 FX).
Physics wear addend (replacement value of cycle fade, per side): 0.82 / **1.63** / 2.45 €/MWh for cycle share 25 / **50** / 75 % (ASSUMED split).
Lifecycle: 15 years, real discount 7%, price year repeated, no augmentation, EoL 80 % SoH.

| LP wear addend (€/MWh per side) | Year-1 market cash (€) | Year-1 EFC | SoH after 15 y, base (%) | First year < 80 % | 15-y NPV base (€) | NPV cycle share 25 % | NPV cycle share 75 % |
|---|---|---|---|---|---|---|---|
| 0 | 74,862 | 627 | 72.7 | 12 | 616,202 | 624,942 | 607,434 |
| 0.5 | 74,494 | 610 | 73.1 | 12 | 614,577 | 622,719 | 606,400 |
| 1 | 73,621 | 581 | 73.9 | 12 | 609,099 | 616,186 | 601,989 |
| 1.63 | 73,051 | 561 | 74.5 | 12 | 605,679 | 612,073 | 599,264 |
| 2.5 | 72,129 | 539 | 75.1 | 13 | 599,310 | 604,922 | 593,683 |
| 5 | 69,535 | 458 | 77.4 | 14 | 581,768 | 584,733 | 578,795 |
| 7.5 | 67,246 | 392 | 79.2 | 15 | 566,557 | 567,431 | 565,680 |
| 10 | 66,015 | 346 | 80.5 | >15 | 559,153 | 558,615 | 559,692 |
| 15 | 59,802 | 273 | 82.5 | >15 | 511,392 | 509,031 | 513,759 |
| 20 | 54,436 | 212 | 84.2 | >15 | 467,459 | 463,708 | 471,211 |

NPV-optimal addend (on this grid): cycle share 25 % → 0; 50 % → **0**; 75 % → 0 €/MWh (published preset: 5).

Check: addend 5 cash minus 5 €/MWh × throughput = 60,379 € (published climatology lock with sourced preset: 60,379 €).

![degradation sweep](degradation_sweep.png)

Year-1 daily market cash vs the published addend 5 (7-day block bootstrap, 400 draws):
- wear_0_minus_wear_5: +14.63 €/day, 90% CI [8.05, 22.49]
- wear_0.5_minus_wear_5: +13.62 €/day, 90% CI [7.10, 21.06]
- wear_1_minus_wear_5: +11.23 €/day, 90% CI [5.12, 17.53]
- wear_1.63_minus_wear_5: +9.66 €/day, 90% CI [4.26, 15.31]
- wear_2.5_minus_wear_5: +7.13 €/day, 90% CI [2.91, 12.16]
- wear_7.5_minus_wear_5: -6.29 €/day, 90% CI [-10.97, -1.77]
- wear_10_minus_wear_5: -9.67 €/day, 90% CI [-14.96, -4.22]
- wear_15_minus_wear_5: -26.74 €/day, 90% CI [-34.28, -18.62]
- wear_20_minus_wear_5: -41.48 €/day, 90% CI [-53.58, -29.29]

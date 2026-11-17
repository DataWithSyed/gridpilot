# Warranty EFC cap as an explicit LP constraint (paper only)

Window 2025-11-01 → 2026-10-30 (364 days, 8736 h). Policy: locked cost-aware LP on causal 90-day hour-of-day climatology P50, settled at realised DA.
Cash: market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear not deducted. Battery 1 MW / 2 MWh. Physics wear addend 1.63 €/MWh per side.
ASSUMED warranty: 365 EFC/yr, at most 2 EFC/day; budget accrues pro rata, causal (no look-ahead) except the hindsight row.
Lifecycle as in DEGRADATION_SWEEP.md: 15 y, 7 % real, price year repeated, SoH 1.0/0.9/0.8/0.7 re-runs, EoL 80 %.

| Policy | Description | Year-1 market cash (€) | Year-1 EFC | Max EFC/day | ≤365 EFC every year | SoH after 15 y (%) | 15-y NPV base (€) | NPV cycle share 25 % | NPV cycle share 75 % |
|---|---|---|---|---|---|---|---|---|---|
| `proxy_addend10` | addend 10, no cap (published proxy) | 66,015 | 346 | 1.80 | yes | 80.5 | 559,153 | 558,615 | 559,692 |
| `physics_uncapped` | addend 1.63, no cap (breaks a 365 EFC/yr warranty) | 73,051 | 561 | 1.80 | no | 74.5 | 605,679 | 612,073 | 599,264 |
| `physics_flat_cap` | addend 1.63 + flat 1 EFC/day cap (unused lost) | 65,641 | 356 | 1.00 | yes | 80.2 | 554,890 | 554,636 | 555,143 |
| `physics_bank_cap` | addend 1.63 + banked 365 EFC/yr budget, ≤2 EFC/day | 66,198 | 364 | 1.80 | yes | 80.0 | 559,215 | 559,185 | 559,245 |
| `physics_shadow_5` | addend 1.63 + banked budget + adaptive shadow addend ≤5 (bank ref 30 EFC) | 67,261 | 364 | 1.80 | yes | 80.0 | 568,009 | 567,973 | 568,045 |
| `physics_shadow_10` | addend 1.63 + banked budget + adaptive shadow addend ≤10 (bank ref 30 EFC) | 65,773 | 351 | 1.80 | yes | 80.4 | 556,130 | 555,733 | 556,527 |
| `physics_shadow_20` | addend 1.63 + banked budget + adaptive shadow addend ≤20 (bank ref 30 EFC) | 65,589 | 344 | 1.43 | yes | 80.6 | 554,965 | 554,354 | 555,577 |
| `hindsight_addend_365` | constant addend 8.77 tuned IN-SAMPLE to 365 EFC (hindsight) | 66,740 | 365 | 1.80 | no | 80.0 | 563,929 | 563,947 | 563,912 |

Proxy row reproduces the published addend-10 NPV (559,153 €): **True**. Hindsight addend that lands on 365 EFC in-sample: 8.77 €/MWh.

![EFC cap](efc_cap.png)

Year-1 daily market cash vs the addend-10 proxy (7-day block bootstrap, 400 draws):
- physics_uncapped_minus_proxy_addend10: +19.33 €/day, 90% CI [11.39, 26.55]
- physics_flat_cap_minus_proxy_addend10: -1.03 €/day, 90% CI [-4.20, 2.06]
- physics_bank_cap_minus_proxy_addend10: +0.50 €/day, 90% CI [-3.33, 4.57]
- physics_shadow_5_minus_proxy_addend10: +3.42 €/day, 90% CI [-2.13, 8.39]
- physics_shadow_10_minus_proxy_addend10: -0.66 €/day, 90% CI [-4.53, 2.55]
- physics_shadow_20_minus_proxy_addend10: -1.17 €/day, 90% CI [-5.61, 2.91]
- hindsight_addend_365_minus_proxy_addend10: +1.99 €/day, 90% CI [0.75, 3.57]

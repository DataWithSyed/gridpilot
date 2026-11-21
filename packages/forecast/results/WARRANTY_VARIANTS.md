# Warranty contract variants: nameplate-throughput basis and annual reset (paper only)

Policy: locked cost-aware LP on causal 90-day hour-of-day climatology P50, settled at realised DA. Cash: market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear not deducted. Battery 1 MW / 2 MWh nameplate, physics addend 1.63 €/MWh per side.
ASSUMED: 365 units/yr, ≤ 2 units/day, bank ref 30, shadow λ_max 5. Bases: `efc` = (grid_in + grid_out) / (2 x current usable energy); `nameplate_discharge` = grid_out / nameplate energy (2 MWh). Annual reset: at each 1 Nov anniversary (commissioning 2023-11-01); windows end 30 Oct, so 31 Oct is not traded. Contract forms are stylised, not a specific vendor warranty.

## Part A — 15-y lifecycle on 2025-11-01 → 2026-10-30 (SoH re-runs, price year repeated)

| Policy | Basis | Year-1 cash (€) | Year-1 EFC (current) | Year-1 discharge / nameplate | EFC (current) at SoH 0.7 | SoH after 15 y (%) | 15-y EFC | 15-y NPV base (€) | NPV share 25 % | NPV share 75 % |
|---|---|---|---|---|---|---|---|---|---|---|
| bank | efc | 66,198 | 364.0 | 345.6 | 364.0 | 80.0 | 5,460 | 559,215 | 559,185 | 559,245 |
| bank | nameplate_discharge | 67,017 | 383.4 | 364.0 | 535.0 | 78.3 | 6,427 | 578,917 | 579,846 | 577,932 |
| shadow_5 | efc | 67,261 | 363.8 | 345.4 | 364.0 | 80.0 | 5,458 | 568,009 | 567,973 | 568,045 |
| shadow_5 | nameplate_discharge | 68,197 | 380.5 | 361.2 | 502.1 | 78.6 | 6,260 | 585,650 | 586,549 | 584,718 |

`efc` rows reproduce v0.8.0: {'bank': True, 'shadow_5': True}.

- bank: nameplate − efc, year-1 daily cash at SoH 1.0: +2.25 €/day [90 % CI 1.30, 3.15]
- shadow_5: nameplate − efc, year-1 daily cash at SoH 1.0: +2.57 €/day [90 % CI 1.36, 4.00]

## Part B — continuous path 2023-11-01 → 2026-10-30 (SoC carried, SoH updated each anniversary)

| Policy | Reset | Basis | 3-y cash (€) | PV at 7 % (€) | EFC (current) per year | discharge / nameplate per year | SoH after 3 y (%) | Meets own warranty every year |
|---|---|---|---|---|---|---|---|---|
| bank | none | efc | 162,504 | 140,925 | 365 / 364 / 364 | 347 / 341 / 336 | 96.00 | yes |
| bank | none | nameplate_discharge | 166,170 | 144,113 | 384 / 389 / 394 | 365 / 364 / 364 | 95.87 | yes |
| bank | annual | efc | 162,504 | 140,925 | 365 / 364 / 364 | 347 / 341 / 336 | 96.00 | yes |
| bank | annual | nameplate_discharge | 166,170 | 144,113 | 384 / 389 / 394 | 365 / 364 / 364 | 95.87 | yes |
| shadow_5 | none | efc | 163,889 | 142,083 | 365 / 364 / 364 | 347 / 341 / 336 | 96.00 | yes |
| shadow_5 | none | nameplate_discharge | 167,852 | 145,525 | 384 / 389 / 390 | 365 / 364 / 360 | 95.88 | yes |
| shadow_5 | annual | efc | 163,889 | 142,083 | 365 / 364 / 364 | 347 / 341 / 336 | 96.00 | yes |
| shadow_5 | annual | nameplate_discharge | 167,852 | 145,525 | 384 / 389 / 390 | 365 / 364 / 360 | 95.88 | yes |

Daily-cash differences over the 1,093 days (7-day block bootstrap, 400 draws):
- bank|efc|annual_minus_none: +0.00 €/day [90 % CI 0.00, 0.00]
- bank|nameplate_discharge|annual_minus_none: -0.00 €/day [90 % CI -0.00, 0.00]
- bank|none|nameplate_minus_efc: +3.35 €/day [90 % CI 2.74, 3.99]
- bank|annual|nameplate_minus_efc: +3.35 €/day [90 % CI 2.74, 3.99]
- shadow_5|efc|annual_minus_none: -0.00 €/day [90 % CI -0.00, 0.00]
- shadow_5|nameplate_discharge|annual_minus_none: -0.00 €/day [90 % CI -0.00, -0.00]
- shadow_5|none|nameplate_minus_efc: +3.63 €/day [90 % CI 2.84, 4.45]
- shadow_5|annual|nameplate_minus_efc: +3.63 €/day [90 % CI 2.84, 4.45]

![warranty variants](warranty_variants.png)

Paper trading only. These are backtests on historical day-ahead prices with a climatology forecast, not trading performance.

# Degradation-aware dispatch (paper only)

Added 2026-11-16 (v0.7.0). Code: `packages/forecast/src/gridpilot_forecast/degradation.py`; script `packages/forecast/scripts/run_degradation_sweep.py`; results [`DEGRADATION_SWEEP.md`](../packages/forecast/results/DEGRADATION_SWEEP.md) / `degradation_sweep.json` / `degradation_sweep.png`.

## Question

Every cost-aware result so far charges an ASSUMED **5 €/MWh** wear addend on each side of the LP (charge and discharge). That number decides how hard the battery cycles. Here the addend becomes a decision. For each value, how much does the battery cycle, how fast does it lose capacity, and which value maximises lifetime value once the lost capacity is fed back into later years?

## Method

- **Dispatch:** the published `schedule` policy. A causal 90-day hour-of-day climatology P50 feeds a locked cost-aware daily LP, settled at realised DE-LU DA prices. Window 2025-11-01 → 2026-10-30, 8,736 h, sourced ECC fee 0.015 €/MWh. The addend-5 run reproduces the published lock to the euro (60,379 €).
- **Market cash** is net of fees only. Wear is not a cash flow. It shows up as lost capacity.
- **SoH feedback:** each addend is re-run for the full year at usable energy × SoH, for SoH ∈ {1.0, 0.9, 0.8, 0.7}. Later years interpolate linearly between those runs, and SoH is held at its start-of-year value within a year.
- **Fade model:** calibrated so that NREL's **15-year lifetime at about one cycle per day** ends at 80 % SoH. The 20 % fade is split between cycling and calendar ageing: 50/50 is ASSUMED, with 25 % and 75 % as sensitivities. Fade is linear in EFC and in years. EFC = (grid in + grid out) / (2 × energy).
- **Physics reference:** the replacement value of cycle fade, k × cabinet cost / 2 per side. Cabinet cost is NREL's 2024 Li-ion cabinet figure of **210 $/kWh** × the 2026 mid index **0.92**, converted at the ECB 2024 average of **1.0824 USD/EUR**, giving **178.5 €/kWh**. The resulting addend is **1.63 €/MWh** (0.82 / 2.45 at the 25 % / 75 % cycle shares).
- **Lifecycle:** 15 years, ASSUMED real discount rate 7 %, the price year repeated (no price outlook), no augmentation and no residual value.

## Results

| Addend (€/MWh/side) | Year-1 market cash (€) | Year-1 EFC | SoH after 15 y | First year < 80 % | 15-y NPV (€) |
|---|---|---|---|---|---|
| 0 | 74,862 | 627 | 72.7 % | 12 | **616,202** |
| 1.63 (physics) | 73,051 | 561 | 74.5 % | 12 | 605,679 |
| 5 (published preset) | 69,535 | 458 | 77.4 % | 14 | 581,768 |
| 10 | 66,015 | 346 | 80.5 % | > 15 | 559,153 |
| 20 | 54,436 | 212 | 84.2 % | > 15 | 467,459 |

- **The published 5 €/MWh addend is too conservative for this battery and market.** Even with fade fed back, NPV falls monotonically with the addend. The best value on the grid is the lowest addend, 0 (616.2 k€), which is +34.4 k€ (+5.9 %) over the preset's 581.8 k€. The same holds at cycle shares of 25 % and 75 %. In year 1 the preset leaves **+14.63 €/day [8.05, 22.49]** of market cash on the table compared with addend 0, and **+9.66 [4.26, 15.31]** compared with the physics addend 1.63.
- **Why:** usable energy is worth about 690 € per year per SoH point (cash scales almost linearly with SoH). The extra cycles bought by a lower addend still earn more than the capacity they burn under linear fade.
- **The binding constraint in practice is the warranty, not the economics.** At addend 0 the battery runs 627 EFC/yr (1.7/day), well beyond NREL's ~1/day lifetime basis and outside the range where a linear fade model is trustworthy. Holding about 1 cycle/day takes an addend of about **10 €/MWh** (346 EFC/yr). That costs 57.0 k€ of NPV vs addend 0, so a throughput warranty is worth pricing explicitly.
- **Decision:** published results keep the 5 €/MWh preset, so earlier numbers stay comparable. For new work the recommended setting is the physics addend (~1.6 €/MWh) **plus an explicit EFC cap** taken from the asset's warranty, rather than a single wear number standing in for both.

## Limitations

- Linear fade with no depth-of-discharge, C-rate or temperature dependence. Heavy cycling at 1.7/day is an extrapolation of the 1/day calibration.
- The 50/50 cycle/calendar split, the 80 % end of life, the 7 % discount rate and the repeated price year are ASSUMED. NREL's cabinet cost is a US 2024 bottom-up figure, not a European quote.
- There is no augmentation, residual value or replacement cash flow. A higher SoH at year 15 is not credited, which slightly favours heavy cycling. At about 2 MWh × 178.5 €/kWh, the 4.7-point SoH gap between addends 0 and 5 would be worth about 6 k€ discounted, far less than the 34 k€ NPV gap.
- The fan is the climatology P50, not the published ML path (65,473 €). Paper trading only, no exchange connectivity.

## References

- Cole, W., Ramasamy, V., Turan, M. (2025). *Cost Projections for Utility-Scale Battery Storage: 2025 Update*. NREL/TP-6A40-93281. https://www.nrel.gov/docs/fy25osti/93281.pdf (Fig. 1 cabinets 210 $/kWh; Table 2 mid 2026 index 0.92; Sec. 3 lifetime 15 y at ~1 cycle/day). Retrieved 2026-11-16.
- ECB euro foreign exchange reference rates, series EXR.A.USD.EUR.SP00.A, 2024 annual average 1.0824. Retrieved 2026-11-16.

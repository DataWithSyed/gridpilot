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
- **Decision:** published results keep the 5 €/MWh preset, so earlier numbers stay comparable. For new work the recommended setting is the physics addend (~1.6 €/MWh) **plus an explicit EFC cap** taken from the asset's warranty, rather than a single wear number standing in for both. That cap is implemented and tested below (v0.8.0).

## Warranty EFC cap as an LP constraint (2026-11-17, v0.8.0)

Code: `max_throughput_mwh` on `solve_day_lp_with_costs` (default `None`, so every earlier result is unchanged) and `EfcBudget` in `degradation.py`. Script `packages/forecast/scripts/run_efc_cap.py`; results [`EFC_CAP.md`](../packages/forecast/results/EFC_CAP.md) / `efc_cap.json` / `efc_cap.png`.

**Question.** The sweep above needs an addend of ~10 €/MWh to hold ~1 EFC/day, so one number does two jobs: wear cost and warranty. Does the physics addend (1.63) plus an explicit warranty budget do better than the addend-10 proxy?

**Method.** Same lock, window, fee, SoH re-runs and lifecycle as above. Each day the LP gets one extra constraint, Σ(grid in + grid out) ≤ 2 × usable energy × allowance. The allowance comes from a causal budget (nothing looks ahead):

- `flat`: 365/365 = 1 EFC every day; unused allowance is lost.
- `bank`: 1 EFC/day accrues and unused EFC carry forward; one day may spend up to 2 EFC.
- `shadow`: `bank` plus an extra addend λ_max × (1 − bank / 30 EFC), clipped to [0, λ_max]. Cycles are cheap while the bank is full and dear when it is nearly spent. λ_max ∈ {5, 10, 20}.
- Reference arms: the addend-10 proxy, the uncapped physics addend (breaks the warranty), and a constant addend bisected in-sample to land on 365 EFC (8.77 €/MWh; hindsight).

ASSUMED: 365 EFC/yr and ≤ 2 EFC/day (illustrative warranty terms, not from a real warranty), bank reference 30 EFC, EFC counted on usable energy at the current SoH (same convention as the sweep).

**Results** (15-y NPV of market cash, base fade):

| Policy | Year-1 market cash (€) | Year-1 EFC | ≤ 365 EFC every year | SoH after 15 y | 15-y NPV (€) |
|---|---:|---:|---|---:|---:|
| Addend 10, no cap (published proxy) | 66,015 | 346 | yes | 80.5 % | 559,153 |
| Addend 1.63, no cap (reference, breaks the warranty) | 73,051 | 561 | no | 74.5 % | 605,679 |
| 1.63 + flat 1 EFC/day cap (unused allowance lost) | 65,641 | 356 | yes | 80.2 % | 554,890 |
| 1.63 + banked 365 EFC/yr budget, ≤ 2 EFC/day | 66,198 | 364 | yes | 80.0 % | 559,215 |
| 1.63 + banked budget + shadow addend ≤ 5 | 67,261 | 364 | yes | 80.0 % | **568,009** |
| 1.63 + banked budget + shadow addend ≤ 10 | 65,773 | 351 | yes | 80.4 % | 556,130 |
| 1.63 + banked budget + shadow addend ≤ 20 | 65,589 | 344 | yes | 80.6 % | 554,965 |
| Constant addend 8.77, tuned in-sample to 365 EFC (hindsight) | 66,740 | 365 | no (366–368 in later years) | 80.0 % | 563,929 |

- The proxy row reproduces 559,153 €. The banked cap matches it (559,215 €) and uses the budget exactly. Year-1 daily cash vs proxy +0.50 [−3.33, 4.57] €/day.
- Shadow ≤ 5 is the best causal variant: **568,009 €** (+8.9 k€, +1.6 %), and it beats the hindsight constant addend (563,929 €). Year-1 daily CI vs proxy +3.42 [−2.13, 8.39] includes 0, and λ_max was picked from three values on this window. Treat it as a lead, not a result.
- The flat cap is the worst capped option (554,890 €).
- At cycle shares of 25 % and 75 %, shadow ≤ 5 stays best and the flat cap stays worst. Banked vs proxy is a tie within 0.6 k€ either way: 559,185 vs 558,615 € at 25 %, and 559,245 vs 559,692 € at 75 % (see `EFC_CAP.md`).

**Decision.** For a warranty-bound asset, configure the physics addend plus the `bank` budget. It meets the warranty by construction with no tuning, at the proxy's value. Published results keep the 5 €/MWh preset. A shadow-price rule needs an out-of-sample test (a second year or a held-out λ choice) before it becomes a default. That test is below (v0.9.0).

**Limitations.** The ASSUMED warranty terms are illustrative. Real warranties often count throughput on nameplate energy, and some reset yearly. One price year is repeated. Linear fade. The same climatology fan and paper trading only as above.

## Out-of-sample test of the warranty budgets (2026-11-20, v0.9.0)

Code: `packages/forecast/src/gridpilot_forecast/policy_selection.py` (`Candidate`, `select_policy`, `bisect_addend`, `walk_forward_splits`, `regret`). Script `packages/forecast/scripts/run_efc_oos.py`; results [`EFC_OOS.md`](../packages/forecast/results/EFC_OOS.md) / `efc_oos.json` / `efc_oos.png`.

**Question.** v0.8.0 picked λ_max and the "hindsight" constant addend on the same year it reported. Do those choices hold when they are made on earlier data?

**Method.** Three years of the same public Energy-Charts DE-LU day-ahead cache: W1 2023-11-01 → 2024-10-30, W2 2024-11-01 → 2025-10-30, W3 2025-11-01 → 2026-10-30 (the v0.8.0 window). Every window is scored with the same lock, sourced fee, SoH re-runs and 15-y lifecycle. A candidate is chosen on the calibration window(s) by a rule fixed in advance: the highest mean 15-y NPV among candidates whose calibration year-1 EFC ≤ 365.5 in every calibration window, otherwise the lowest EFC. It is then scored on the test window. The constant-addend candidate is bisected to 365 EFC on the calibration window(s) (mean of the per-window values for the expanding split) and carried unchanged. Two pools: `all` (including that addend) and `budget_only` (flat / bank / shadow, compliant by construction). Regret = NPV gap to the best warranty-compliant policy on the test window; it is not defined when the chosen policy itself breaks the warranty.

**Results.** See the table in [`RESULTS.md` §5e](RESULTS.md).

- The constant addend needed for 365 EFC moves from 10.93 (W1) to 14.79 (W2) to 8.79 €/MWh (W3). Carried forward, it breaks the warranty in W2 (435 EFC) and under-uses it in W3 (280 EFC, regret 52.0 k€; expanding split 325 EFC, regret 22.8 k€).
- The addend-10 proxy breaks the assumed warranty in W1 (408 EFC) and W2 (450 EFC).
- `budget_only` selects shadow ≤ 5 on every split, and it is also the best feasible policy on every test window (regret 0). Test-window daily cash vs bank: +0.67 [−0.71, 2.08] (W2) and +2.92 [−2.05, 6.76] €/day (W3). Both CIs include 0.

**Decision.** A wear addend is not a warranty control: the right value changes by ±3 €/MWh from year to year. For warranty-bound assets use the physics addend plus a causal budget. Shadow λ_max = 5 is now chosen out of sample and was never worse than the plain bank here, but its edge is not statistically significant, so `bank` remains the conservative default. Published results keep the 5 €/MWh preset.

**Limitations.** Only three years and two rolling splits; a 4-value λ grid; ASSUMED warranty terms (365 EFC/yr, ≤ 2/day, throughput on usable energy, no annual reset; the v0.10.0 section below tests the nameplate basis and the annual reset); each window's price year is repeated over the 15-y lifecycle; climatology fan, not the ML path; paper trading only.

## Warranty contract variants: nameplate-discharge basis and annual reset (2026-11-21, v0.10.0)

Code: `EfcBudget(basis=..., reset=...)`, `warranty_units`, `lp_caps` and `start_warranty_year` in `degradation.py`; `max_discharge_mwh` on `solve_day_lp_with_costs` (default `None`, so earlier results are unchanged). Script `packages/forecast/scripts/run_warranty_variants.py`; results [`WARRANTY_VARIANTS.md`](../packages/forecast/results/WARRANTY_VARIANTS.md), `warranty_variants.json`, `warranty_variants.png`.

The v0.8.0/v0.9.0 budget counted EFC of the *current* usable energy, (grid_in + grid_out) / (2 × E_now), in one cumulative bank. Two stylised alternatives (ASSUMED contract forms, not a specific vendor's warranty):

- **`nameplate_discharge`**: units = grid_out / E_nameplate. Charging losses are not counted, and the budget does not shrink as the battery fades. The LP gets a cap on Σ grid_out instead of Σ(grid_in + grid_out).
- **`annual`**: the bank is cleared at each warranty anniversary (1 Nov, commissioning), so unused allowance is lost and the shadow addend restarts from an empty bank.

**Part A, 15-y lifecycle (same window, SoH re-runs and NPV as v0.8.0; physics addend 1.63; the `efc` rows reproduce 559,215 / 568,009 €):**

| Policy | Basis | Year-1 EFC (current) | EFC at SoH 0.7 | SoH after 15 y | 15-y NPV |
|---|---|---|---|---|---|
| bank | efc | 364.0 | 364.0 | 80.0 % | 559,215 € |
| bank | nameplate_discharge | 383.4 | 535.0 | 78.3 % (below EoL in year 14) | **578,917 €** |
| shadow 5 | efc | 363.8 | 364.0 | 80.0 % | 568,009 € |
| shadow 5 | nameplate_discharge | 380.5 | 502.1 | 78.6 % (below EoL in year 15) | **585,650 €** |

Year-1 daily cash, nameplate − efc: bank +2.25 [1.30, 3.15], shadow 5 +2.57 [1.36, 4.00] €/day (90 % block-bootstrap CI). That is significant, but it is a contract effect, not a better strategy. The same physical battery is allowed about 5 % more cycling when new (charging losses are not counted) and up to 47 % more when faded. The NPV gain (+17.6 to +19.7 k€) is about twice the shadow-vs-bank gain (+8.8 k€), and it is paid for with faster fade (below 80 % SoH before year 15). The NPV gives no credit for the lower residual SoH, so it overstates the benefit.

**Part B, continuous path 2023-11-01 → 2026-10-30** (1,093 trading days; SoC carried over; SoH updated at each anniversary): an **annual reset gives results identical to the cumulative bank** (all four policy × basis pairs differ by < 0.01 €/day). The bank is already empty at every anniversary. The cap binds on 348 / 364 / 274 days a year for the bank and 289 / 240 / 103 for shadow 5, so there is no surplus to lose. Nameplate vs efc over the path: bank +3.35 [2.74, 3.99], shadow 5 +3.63 [2.84, 4.45] €/day. 3-y cash 166,170 vs 162,504 € (bank), and SoH after 3 years 95.87 vs 96.00 %.

**Decision.** Model the warranty in the form the contract uses. The basis matters more than the allocation rule, and the annual reset is harmless for an asset that uses its full budget. Defaults stay `basis="efc"`, `reset="none"`. Paper trading only.

## Asset value: terminal SoH credit and augmentation (2026-11-23, v0.11.0)

The v0.7.0 lifecycle counts market cash only. A policy that ends year 15 with less SoH is not charged for the capacity it used up, and one that ends below the 80 % EoL is not charged for restoring it. `gridpilot_forecast.asset_value.lifecycle_asset` keeps the same SoH path and cash interpolation and adds:

- **terminal `marginal`** (internally consistent with the physics addend): ± (SoH₁₅ − 0.8) · E · cabinet cost at year 15, a credit above EoL and a charge below it;
- **terminal `remaining_life`** (upper sensitivity): (SoH₁₅ − 0.8) / 0.2 · E · cabinet cost, i.e. straight-line remaining life of a whole cabinet;
- **augmentation**: at the end of any year (except the last) in which SoH falls below 0.8, capacity is added back to 0.8 at 1.0× (sensitivity 0.7×) the cabinet cost, paid that year; the added cells then fade like the fleet.

Cabinet cost 178.5 €/kWh (NREL/TP-6A40-93281, ECB 2024 FX), flat in real terms. All three conventions are ASSUMED. Script `packages/forecast/scripts/run_asset_value.py` re-values the stored one-year SoH re-runs of v0.7.0 and v0.10.0 without re-solving any LP. With no asset terms it reproduces every published NPV exactly (max |diff| 0 €). Results: [`ASSET_VALUE.md`](../packages/forecast/results/ASSET_VALUE.md), `asset_value.json`, `asset_value.png`.

**Wear-addend sweep (cycle share 50 %), 15-y NPV:**

| Addend €/MWh/side | SoH₁₅ | Market only | + marginal | + remaining life | augment + marginal |
|---|---|---|---|---|---|
| 0 | 72.7 % | 616,202 € | 606,743 € | 568,910 € | 608,584 € |
| 1.63 (physics) | 74.5 % | 605,679 € | 598,550 € | **570,035 €** | 599,546 € |
| 5 (preset) | 77.4 % | 581,768 € | 578,349 € | 564,672 € | 578,515 € |
| 10 | 80.5 % | 559,153 € | 559,776 € | 562,269 € | 559,776 € |

- Under the consistent `marginal` credit, **addend 0 still wins** at every cycle share; its lead over the preset shrinks from 34.4 to 28.4 k€ (cycle share 25 %: 40.2 → 37.2 k€; 75 %: 28.6 → 19.5 k€). Augmentation changes it by < 2 k€ (30.1 k€ at 1.0×, 32.0 k€ at 0.7×).
- Only the strict `remaining_life` valuation moves the optimum: to the physics addend 1.63 at a 50 % cycle share (but 0–1.63 lie within 1.1 k€, a flat top) and to addend 10 at a 75 % cycle share; at 25 % it stays 0. The v0.7.0 conclusion ("the preset 5 is too conservative") survives every convention: addend 5 is never the best.

**Warranty basis (v0.10.0 Part A), nameplate-discharge minus EFC basis, 15-y NPV:**

| Policy | Market only | + marginal | + remaining life | augment + marginal |
|---|---|---|---|---|
| bank | +19,702 € | +17,416 € | +8,271 € | +17,442 € |
| shadow 5 | +17,641 € | +15,746 € | +8,165 € | +15,746 € |

- The v0.10.0 caveat was right: crediting the asset cuts the nameplate-basis gain by **12 %** (marginal) to **58 %** (remaining life), but it stays positive under every convention tested. The EFC-basis policies end at 80.0 % SoH, so their terms are ≈ 0.

**Decision.** Report lifecycle NPVs with the `marginal` terminal term from now on, as the convention consistent with the physics wear addend; keep `remaining_life` as a stress test. The published 5 €/MWh preset and all defaults are unchanged (`terminal="none"` reproduces v0.7.0–v0.10.0). Deterministic re-valuation, no confidence intervals. Paper trading only.

## Limitations

- Linear fade with no depth-of-discharge, C-rate or temperature dependence. Heavy cycling at 1.7/day is an extrapolation of the 1/day calibration.
- The 50/50 cycle/calendar split, the 80 % end of life, the 7 % discount rate and the repeated price year are ASSUMED. NREL's cabinet cost is a US 2024 bottom-up figure, not a European quote.
- Asset terms (v0.11.0) are valuation conventions, not market quotes: cabinet cost held flat in real terms, augmentation restores only to EoL and fresh cells are assumed to fade like the fleet, and no salvage or decommissioning cost is included. Under the consistent `marginal` credit the 4.7-point SoH gap between addends 0 and 5 is worth 6.0 k€ discounted, far less than the 34 k€ NPV gap (it was estimated at about 6 k€ before v0.11.0).
- The fan is the climatology P50, not the published ML path (65,473 €). Paper trading only, no exchange connectivity.

## References

- Cole, W., Ramasamy, V., Turan, M. (2025). *Cost Projections for Utility-Scale Battery Storage: 2025 Update*. NREL/TP-6A40-93281. https://www.nrel.gov/docs/fy25osti/93281.pdf (Fig. 1 cabinets 210 $/kWh; Table 2 mid 2026 index 0.92; Sec. 3 lifetime 15 y at ~1 cycle/day). Retrieved 2026-11-16.
- ECB euro foreign exchange reference rates, series EXR.A.USD.EUR.SP00.A, 2024 annual average 1.0824. Retrieved 2026-11-16.

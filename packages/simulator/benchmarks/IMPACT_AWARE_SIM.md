# Impact-aware planning: the fair baseline for the price-impact stress test (v0.20.0)

**Paper trading only. No orders, no exchange connectivity.** Run 2026-12-17 with `packages/simulator/scripts/run_impact_aware_sim.py` (14 replays, 640 s).

## Why

v0.19.0 charged every settled tick p + k q for the unit's own price impact, but the lock was still *planned* as a price taker. Exclusive Links, by contrast, was cleared on each alternative's impacted prices. That made the lock a straw man and overstated the Exclusive Links advantage under impact. In v0.20.0 the cost-aware LP can plan against the same impact: it maximises sum p q - k q^2 instead of sum p q.

## Method

- `solve_day_lp_with_costs(..., impact_eur_mwh_per_mw=k, impact_segments=8)`. The convex k q^2 dt term is added as an exact piecewise-linear envelope: each charge and discharge variable is split into 8 segments with rising marginal cost k (2s+1) w / dt. It is exact at the breakpoints and over-states the cost between them by at most k w^2 / 4. k = 0 leaves the LP unchanged (tested).
- `SimConfig(impact_aware_planning=True)` (CLI `--impact-aware-planning`) applies it to the lock and to every Exclusive Links candidate. Settlement is identical to v0.19.0.
- Same harness as v0.19.0: 2025-11-01 to 2026-10-30, ML lag1-res fans replayed, lock at 12:00 D-1, sourced fee, wear 5 EUR/MWh ASSUMED. Same PROXY slope, 3.57 EUR/MWh per GW. Fleets of 0 / 250 / 1,000 / 2,000 MW.
- Pre-declared at 1,000 MW: (a) lock aware - lock taker; (b) xlinks aware - lock aware. Daily-net 7-day block bootstrap, 400 draws, 90 % CI.

## Results (net per 1 MW / 2 MWh unit after fee and wear, EUR over the window)

| Fleet MW | k | Lock, taker-planned | Lock, impact-aware | Xlinks, taker-planned | Xlinks, impact-aware |
|---|---|---|---|---|---|
| 0 | 0 | 74,295 | (same) | 78,065 | (same) |
| 250 | 0.89 | 72,723 | 72,722 | 76,588 | 76,467 |
| 1,000 | 3.57 | 68,009 | **68,489** | 72,163 | 71,841 |
| 2,000 | 7.13 | 61,724 | **64,143** | 66,790 | 66,983 |

| Fleet MW | (a) lock aware - taker, EUR/day | (b) xlinks aware - lock aware, EUR/day | xlinks aware - taker, EUR/day |
|---|---|---|---|
| 250 | -0.00 [-0.68, +0.50] | +10.29 [+8.11, +12.78] | -0.33 [-1.26, +0.44] |
| **1,000 (pre-declared)** | **+1.32 [-0.03, +2.54]** | **+9.21 [+7.06, +11.32]** | -0.88 [-2.09, +0.06] |
| 2,000 | +6.65 [+4.73, +8.38] | +7.80 [+5.99, +9.20] | +0.53 [-0.85, +1.66] |

1. **Planning for impact pays only for large fleets.** At 1 GW the impact-aware lock gains +1.32 EUR/day. The 90 % CI touches zero, so this is not significant at the pre-declared size. At 2 GW it gains +6.65 EUR/day and recovers 2,419 EUR of the 12,571 EUR impact cost. It does this by spreading the same cycle over more hours at lower power: mean |q| when active falls from 0.89 to 0.60 MW at 1 GW and to 0.49 MW at 2 GW, with active hours rising from 2,151 to 2,877 and 3,335. Net-loss days fall from 25 to 17 at 1 GW.
2. **The Exclusive Links edge survives the fair baseline, but it is smaller.** Against an impact-aware lock it is +9.21 [7.06, 11.32] EUR/day at 1 GW, against +11.41 in v0.19.0, and +7.80 at 2 GW against +13.92. The v0.19.0 growth of the edge with fleet size was largely an artefact of the straw-man lock. With a fair baseline the edge *shrinks* as the fleet grows.
3. **Impact-aware candidates do not help Exclusive Links.** The change is -0.88 at 1 GW and +0.53 at 2 GW, and neither is significant. The exchange's choice among candidates already absorbs most of the impact, and flatter candidates give up some spread.

## Caveats

- The slope is a PROXY (reduced form, linear, one value for all hours), as in v0.19.0. Steep curve tails are ignored.
- The impact is planned on the P50 path. Forecast error and impact interact, and that interaction is not modelled.
- Price-taking EUPHEMIA acceptance, no paradoxically rejected blocks and no SAB fee are ASSUMED, as before. The PF oracle dispatch is fixed and not re-optimised under impact.
- Paper results only. They say nothing about real-money performance.

Files: `impact_aware_sim.json`, `impact_aware_sim_daily_net.csv`, `impact_aware_sim.png`.

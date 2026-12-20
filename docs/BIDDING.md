# Day-ahead gate-closure bidding (paper trading only)

GridPilot can now turn a P10/P50/P90 day-ahead fan into an SDAC-style
price-quantity curve and clear it against the realised DE-LU clearing
price. This is a **paper** model of gate-closure bidding. It never
places real orders and does not talk to an exchange.

## When curves are locked

Day-ahead bids for delivery day **D** are treated as submitted at
**12:00 Europe/Berlin on D-1**. The forecast for D uses only prices
with delivery time strictly before D (information that is already
published by that deadline: D-1 prices were released around 12:45 on
D-2). There is no lookahead into D's realised prices.

`gate_closure_time()` in `gridpilot_forecast.bid_curves` returns that
deadline.

## Curve construction

For each hour, a default **3-step** curve is built from the fan and
the cycle addend `add = fee + slippage + degradation` (€/MWh) of the
active cost preset (sourced by default):

- **Buy (charge)** limits run from `p50 - add` (most aggressive) down
  to `p10 - add`. A buy step is accepted when the clearing price is
  **at or below** the limit.
- **Sell (discharge)** limits run from `p50 + add` up to `p90 + add`.
  A sell step is accepted when the clearing price is **at or above**
  the limit.
- Curves are uncrossed: the highest buy limit stays strictly below
  the lowest sell limit (a `0.01` €/MWh gap if `add` is zero).
- Equal limits are merged.

A second **schedule-anchored** family centres the planned MW from the
cost-aware P50 LP as a mid step and offers leftover capacity only in
the P10 / P90 tails, so a hold hour can still react to extremes.

A third **water-value** family centres the same fan width on the
opportunity cost of stored energy instead of the hour's own P50.
At each hour `t`, a finite-difference of *subsequent-hour*
cost-aware LP cash (hours `t+1, t+2, …` on the P50 path) with
respect to energy on hand gives `wv` (€/MWh). Buy limits are
centred at `η_c · wv − add` and sell limits at `wv / η_d + add`.
P50−P10 / P90−P50 still spread the volume. If the reservation would
cross, buy limits are pushed strictly below the lowest sell (the sell
reservation is not lifted, so a realised price equal to `wv` remains
a sell tie). There is **no terminal value** for leftover end-of-day
SoC — the same convention as the locked daily LP — so the last hour's
water value is 0 and a sale is reserved at the cycle addend only.
This is intra-day water value, not a multi-day storage valuation.
Since 2026-11-15 the LPs accept `terminal_value_eur_mwh` (credit for
energy left at the end of the horizon), and `multiday_water_values` /
`extended_horizon_schedule` compute water values and a locked plan on a
48-h path [P50 D, ex-ante proxy D+1]. See *Inter-day water value* below.
A tiny throughput penalty (`1e-4` €/MWh) breaks zero-profit cycle
ties in the water-value LPs only; it does not change the locked
schedule.

## Clearing and partial acceptance

1. **Price clearing.** Inframarginal steps are fully accepted. When a
   limit **equals** the clearing price, `MARGINAL_ACCEPT_FRACTION = 0.5`
   of that step is accepted. This is an **ASSUMED** tie-break: we do
   not have the SDAC residual supply/demand curve, so we cannot
   reproduce official volume matching at the margin.
2. **No simultaneous charge and discharge.** If both sides would
   clear, the volumes are netted.
3. **Physical partial acceptance.** The accepted MW is then walked
   through `apply_dispatch`, which clips to power and SoC. A fill that
   is cut back is labelled `soc_partial`.

The **locked-schedule** baseline is the current approach: solve the
cost-aware LP on P50 at gate closure and take a **price-taking** fill
at the realised clearing price (volume does not depend on how far the
realised price missed the forecast), still clipped to SoC.

## Backtest

Script: `packages/forecast/scripts/run_gate_closure_bidding.py`.

- Window: 2025-11-01 → 2026-10-30, sourced fee preset.
- `--forecast climatology` — causal 90-day hour-of-day P10/P50/P90
  (memory-light).
- `--forecast ml` — walk-forward quantile model, lookback 90 d, refit
  every 7 d, tight Mondrian CQR. **Price-only** in the published run
  (no fundamentals panel).
- Incremental value: moving-block bootstrap on daily net cash, block
  7 days, 400 draws, 90% percentile CI.

Measured numbers, including the honest negative result, live in
[`packages/forecast/results/GATE_CLOSURE_BIDDING.md`](../packages/forecast/results/GATE_CLOSURE_BIDDING.md).

**Headline (climatology re-run 2026-11-14, same 8,736 h window):**
the locked schedule is still **60,379** €. Myopic quantile bids
**13,082** € and anchored bids **17,740** € still underperform it
(€/day **−129.94 [−149.98, −107.28]** and **−117.14 [−139.04, −94.56]**).
Water-value bids reach **30,675** € (212 cycles vs 151 myopic vs 458
locked). That **improves** on myopic quantile bids by **+17,594** €,
**+48.33 [39.45, 58.87]** €/day, but **does not beat** the locked
schedule (**−81.60 [−99.12, −61.52]** €/day). Both new CIs exclude
zero. The locked intertemporal LP remains the better paper policy on
this climatology fan: reservations still miss fills when the P50 path
(and therefore `wv`) is wrong, and leftover end-of-day SoC has no
terminal value. The 2026-11-10 ML price-only fan was **not** re-run
here and is still a negative vs its own lock (quantile **3,566** vs
**75,102**). None of these bidding figures replace the published
cost-aware ML **65,473** € path.

## Inter-day water value (2026-11-15)

Script: `packages/forecast/scripts/run_multiday_water_value.py`. Result:
[`MULTIDAY_WATER_VALUE.md`](../packages/forecast/results/MULTIDAY_WATER_VALUE.md).
Same climatology fan and window. The D+1 path is the climatology P50 on D+1's
hours, which is ex-ante. The 24-h policies reproduce 60,379 € and 30,675 € exactly.

- 48-h lock **60,349** € vs 60,379 (**−0.08 [−0.25, 0.00]** €/day). Every
  day still ends at the SoC floor.
- 48-h water-value bids **30,689** € vs 30,675 (**+0.04 [−1.79, 1.81]**
  €/day), with 178 instead of 212 cycles. The mean last-hour water value
  rises from 0 to 112.98 €/MWh.
- ORACLE (realised D+1 prices): the lock gets **worse** (56,613 €,
  −10.35 [−18.81, −4.24] €/day) and the bids are not significantly
  better (31,298 €, +1.71 [−0.56, 3.84] €/day).

**Did not improve.** Terminal SoC value is not what separates bids
from the lock on this fan. The gap is intra-day: the reservations miss
fills when realised prices leave the P50 shape. The price-taking lock
remains the default DA policy.

## Fill-learned shading of the anchored schedule (2026-12-04, v0.16.0)

`policy="anchored_bids"` keeps the locked P50 LP volumes and adds only a limit, scaled by the hour's
fan: buy planned charge at most at `P50 + k (P90 − P50)`, sell planned discharge at least at
`P50 − k (P50 − P10)`; `k = inf` is the price-taking lock. `anchored_shade="learned"` lets
`gridpilot_forecast.fill_learning.FillLearner` choose k at each gate from the replayed fills of the
last 60 public delivery days (causal; price-taker ASSUMED). On the 12-month ex-ante ML harness every
fixed limit loses against the lock (k = 2: −5.19 €/day; k = 0: −149.6 €/day), because day-level
forecast errors break charge/discharge pairs. The learner converges to the lock (tie). Details:
[`ANCHORED_BIDS_SIM.md`](../packages/simulator/benchmarks/ANCHORED_BIDS_SIM.md), RESULTS 5m.

## What this is not

- Not an exchange API, order gateway, or real bidding interface.
- Not a claim that 75,101 EUR (ML locked schedule in this experiment)
  replaces the published sourced cost-aware ML **65,473** EUR path.
  That published path used fundamentals and PaperAgent risk clips
  (411 cycles vs 479 here). Only same-fan bid-vs-schedule deltas are
  comparable.
- Not a substitute for official SDAC block-order / curve matching.

Paper trading only.

## Spread-aware linked block family (2026-12-05, v0.17.0)

`policy="spread_blocks"` submits the locked P50 cycle as one SDAC linked block family. The parent is a
BUY block on the planned charge hours and the child a SELL block on the planned discharge hours, both
fill-or-kill (EUPHEMIA public description 5.4 / 5.4.1; EPEX Operational Rules 16 Apr 2025; DE-LU allows 10
families per SAB portfolio). With the sell floor L_d = 0 and the charge limit L_c = (L_d V_d − M) / V_c,
the family surplus equals the cycle's cash minus M = m × (fee + slip + wear) × throughput. So the
exchange executes the cycle only when it pays for itself. This avoids the pair-breaking of the v0.16.0
per-hour limits. On the 12-month ex-ante ML harness the pre-declared m = 1 gives +0.38 [+0.16, +0.65] €/day.
That is exactly the lock's 9 net-loss days avoided. It depends on the ASSUMED wear and on price-taking with
no paradoxical rejection. The lock stays the default. Details:
[`SPREAD_BLOCKS_SIM.md`](../packages/simulator/benchmarks/SPREAD_BLOCKS_SIM.md), RESULTS 5n.

## Exclusive Links: candidate cycles (2026-12-06, v0.18.0)

`policy="exclusive_links"` offers up to six candidate cycles per day in one EPEX Exclusive Links family: an
exclusive BUY parent per candidate on its charge hours and a single-period SELL child per discharge hour (EPEX
Operational Rules 16 Apr 2025, Title 1 s.3 and SDAC parameters; EUPHEMIA 5.4.1 / 5.4.2). Limits are set as in
v0.17.0, so each alternative's value equals its cash minus m × (fee + slip + wear) × throughput, and the exchange keeps
the best valid one or none. Candidates are fixed at the 12:00 gate (lock P50, P50 ±1 h, P10, P90, one-EFC cap).
On the 12-month ex-ante ML harness the pre-declared six-candidate m = 1 arm gives **+10.36 [+8.27, +12.83] €/day**
(78,065 vs 74,295 €; market cash alone +9.07 €/day). The lock is kept on only 131 of 355 accepted days. It relies on
price-taking, no paradoxical rejection and an SAB portfolio; the lock stays the default. Details:
[`EXCLUSIVE_LINKS_SIM.md`](../packages/simulator/benchmarks/EXCLUSIVE_LINKS_SIM.md), RESULTS 5o.


## Expanded Exclusive Links candidates (v0.22.0)

Beyond the v0.18.0 six, `resolve_candidates` builds early2/late2 (2 h shifts), p25/p75 (fan midpoints, interpolation PROXY), vol_hi/vol_lo (P50 spread x1.5 / x0.75 around the daily mean) and two_cycle (two-EFC cap). Presets: all6, shift, quantile, vol, ext13. Identical schedules are submitted once and the family is checked against the EPEX cap of 24 exclusive blocks. Result: Pre-declared primary (price taker, N = 0): **ext13 - all6 +1.89 EUR/day [95 % CI +1.44, +2.49]** (net 78,752 vs 78,065 EUR per 1 MW unit-year; lock 74,295). ext13 - lock +12.25 [+9.77, +15.59]. At the 1 GW impact-aware fleet (linear slope PROXY): ext13 - all6 **+2.55 [+1.76, +3.67]**, ext13 - lock +11.76 [+9.12, +14.78] (net 72,770 / 71,841 / 68,489) (paper only).

## Causal candidate pruning (v0.23.0)

With a six-slot cap, the causal top-6 of ext13 loses to the fixed all6 (-2.36 [-4.02, -0.52] EUR/day, pre-declared); scoring duplicates 0 brings it level (-0.03 [-0.43, +0.44], post-hoc). The value of ext13 is in submitting more alternatives at once. Paper only.

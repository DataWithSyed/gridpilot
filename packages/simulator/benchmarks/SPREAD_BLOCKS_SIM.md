# Spread-aware placement: the locked cycle as one SDAC linked block family (v0.17.0, 2026-12-05)

**Paper trading only. No exchange connectivity, no orders. Not real-money performance.**

Script: `packages/simulator/scripts/run_spread_blocks_sim.py` (6 replays, ~3.6 min, < 0.4 GB).
Code: `gridpilot_forecast.block_orders` (`BlockOrder`, `build_spread_family`, `clear_linked_pair`, `apply_outcome`,
`sdac_min_price`), `SimConfig(policy="spread_blocks", spread_margin_mult=..., spread_sell_floor=0.0)`,
CLI `--policy spread_blocks --spread-margin <m>`.

## Question

Plan item 1 remainder, "spread-aware placement (block / linked orders on the charge-discharge price
difference)". v0.16.0 showed that per-hour limits on the locked P50 schedule always lose, because
forecast errors move whole days and break charge/discharge pairs. A battery earns the *spread*. Does
submitting the whole locked cycle as one conditional exchange product help?

## Product (sourced rules)

- **EUPHEMIA public description** (NEMO Committee), section 5.4: a block order has a sense, one price limit,
  per-period volumes and a minimum acceptance ratio. It can only be accepted in or at the money.
  Section 5.4.1, linked blocks: a child needs its parent. An out-of-the-money parent can be accepted
  if its accepted children's surplus compensates it. An out-of-the-money leaf child is never accepted.
- **EPEX SPOT Operational Rules** (16 April 2025), Title 1: block orders carry one price with per-expiry
  quantities and MAR 0.01-1. Linked families need a Smart and Big Block (SAB) portfolio.
  **EPEX Block parameters** (13 Dec 2023): DE-LU allows 10 linked families per SAB portfolio and 7 blocks
  per family. One family per day fits.
- **SDAC price limits** (HMMCP, ACER Decision 02/2026 Annex I; NEMO Committee note, 7 May 2026): maximum
  +4,000 EUR/MWh. The minimum is -500 EUR/MWh, and -600 EUR/MWh from delivery day 29 May 2026.

Family per delivery day (fill-or-kill, MAR = 1), built from the locked cost-aware P50 plan:

- parent = BUY block on the planned net charge hours, limit L_c = (L_d V_d - M) / V_c
- child = SELL block on the planned net discharge hours, limit L_d = 0 EUR/MWh (sell floor, tool choice)
- M = m x (fee + slippage + wear) x (V_c + V_d)

With these limits the family surplus at the realised prices equals the planned cycle's market cash
minus M (tested). The whole cycle therefore executes iff it covers m times its own variable cost
and the discharge VWAP is >= 0. The parent alone executes only if the charge VWAP is <= L_c.
That never happened here. Days whose plan has only one side keep the price-taking lock (1 day).

**ASSUMED:** price taker (a 1 MW family does not move the DE-LU price); no paradoxically rejected
blocks (EUPHEMIA can reject in-the-money blocks); hourly blocks cleared against the hourly mean of
the 15-minute DA prices; no extra fee for an SAB portfolio (not in the public price list). The
outcome is applied at DA publication (about 12:57 D-1). That is not lookahead, because the
exchange decides the blocks with the same prices.

## Harness

Same as v0.13.0-v0.16.0: 2025-11-01 -> 2026-10-30, Energy-Charts DE-LU day-ahead (CC BY 4.0), 100
warm-up days, gate 12:00 Europe/Berlin D-1, published information set, the stored ex-ante `lag1-res`
ML fans replayed, 1 MW / 2 MWh, sourced ECC clearing fee, wear 5 EUR/MWh (**ASSUMED**). The lock
reproduces **74,295 EUR**. The **pre-declared** arm is m = 1 (break-even on the simulator's net objective).

## Results

| Arm | Net after wear + fee (EUR) | Market cash net of fee (EUR) | EFC | Fill share | Families both / none | Net loss days | Worst net day (EUR) | Delta net vs lock, EUR/day [90 % CI] |
|---|---:|---:|---:|---:|---|---:|---:|---|
| lock | 74,295 | 83,880 | 479.3 | 1.000 | - | 9 | -32.4 | - |
| m = 0 | 74,369 | 83,900 | 476.5 | 0.994 | 359 / 3 | 6 | -21.2 | +0.21 [+0.05, +0.42] |
| m = 0.5 | 74,421 | 83,877 | 472.8 | 0.987 | 356 / 6 | 3 | -7.8 | +0.35 [+0.14, +0.60] |
| **m = 1 (pre-declared)** | **74,434** | 83,818 | 469.2 | 0.979 | 353 / 9 | **0** | **0.0** | **+0.38 [+0.16, +0.65]** |
| m = 2 | 73,976 | 82,542 | 428.3 | 0.894 | 323 / 39 | 0 | 0.0 | -0.88 [-1.43, -0.45] |
| m = 5 | 69,491 | 76,157 | 333.3 | 0.695 | 249 / 113 | 0 | 0.0 | -13.20 [-16.94, -9.72] |

The CI is a 7-day moving-block bootstrap of the daily net (market cash - fee - ASSUMED wear), 400 draws, seed 0.
On market cash alone (excluding wear) m = 1 is -0.17 [-0.46, +0.03] EUR/day. The gain is wear avoided on
cycles that did not pay.

## Reading

- **Small, positive, and entirely a loss-day filter.** The m = 1 family rejected 9 cycles. On those days
  the lock lost 0.9-32.4 EUR each (sum -139.9 EUR). Every other day is identical to the lock (difference 0.00),
  so the whole +140 EUR/year (+0.19 %) is the avoided losses. The lock's 9 net-loss days fall to 0.
- **It does not fix forecasting.** Accepted families are the lock's own cycles. When the forecast picks
  the wrong hours on a profitable day, the block still executes the same suboptimal cycle.
- Higher margins reject profitable cycles and lose (m = 2: -0.88 EUR/day; m = 5: -13.2 EUR/day).
- The gain depends on the ASSUMED 5 EUR/MWh wear (market-cash CI includes 0) and on the price-taker /
  no-PRB assumptions. It is too small to matter commercially at 1 MW. **The lock stays the default**;
  `spread_blocks --spread-margin 1` is the recommended *variant* where a SAB portfolio is available.

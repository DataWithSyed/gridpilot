# Exclusive Links: several candidate cycles per day, the exchange keeps the best one (v0.18.0, 2026-12-06)

**Paper trading only. No exchange connectivity, no orders. Not real-money performance.**

Script: `packages/simulator/scripts/run_exclusive_links_sim.py` (5 replays, ~3.5 min, < 0.4 GB).
Code: `gridpilot_forecast.exclusive_links` (`build_alternative`, `build_exclusive_links`, `clear_exclusive_links`,
`apply_exclusive_outcome`, `candidate_price_paths`), `SimConfig(policy="exclusive_links", xlinks_candidates=...,
spread_margin_mult=..., spread_sell_floor=0.0)`, CLI `--policy exclusive_links --xlinks-candidates ... --spread-margin <m>`.

## Question

v0.17.0 submitted the locked P50 cycle as one linked block family. The exchange could only accept or reject that
one cycle, so the whole gain (+0.38 €/day) was a loss-day filter. When the forecast puts the cycle in the wrong
hours, a single family still executes the wrong cycle. Can a battery offer *several* cycles and let the coupling
algorithm keep the best one at the clearing prices?

## Product (sourced rules)

- **EUPHEMIA public description** (NEMO Committee, 18 Dec 2025): s.5.4 block orders (sense, one price limit,
  per-period volumes, minimum acceptance ratio; out-of-the-money blocks are rejected); s.5.4.1 linked blocks (a
  child needs its parent; an out-of-the-money parent can be saved by its accepted children's surplus; an
  out-of-the-money leaf child is never accepted); s.5.4.2 exclusive groups (sum of acceptance ratios <= 1, so with
  MAR = 1 at most one block is accepted; among valid combinations the algorithm maximises economic surplus).
- **EPEX SPOT Operational Rules** (16 April 2025), Title 1 s.3, *Exclusive Links*: a block family combining
  exclusive block orders with child block orders; each child is linked to exactly one exclusive block and cannot
  itself be a parent. SDAC auction parameters in the same document: at most **3** Exclusive Links families per
  portfolio and market area, **24** exclusive blocks per family, **25** children per exclusive parent, **1 period
  per child**, **200** children per portfolio and area. Needs a Smart and Big Block (SAB) portfolio.
- **EPEX SPOT press release, 12 Sep 2024**: Exclusive Links released on GB and then on all SDAC-coupled EPEX
  day-ahead auctions (subject to testing).
- SDAC price limits as in v0.17.0 (+4,000; −500, −600 €/MWh from delivery 29 May 2026).

Family per delivery day, all blocks MAR = 1. For each distinct two-sided candidate plan k:

- exclusive parent k = BUY block on k's net charge hours, limit L_c,k = (L_d V_d,k − M_k) / V_c,k
- children of k = one SELL block per net discharge hour (one period each, as the rules require), limit L_d = 0
- M_k = m × (fee + slippage + wear) × (V_c,k + V_d,k)

If all children of k clear in the money, the value of alternative k at the realised prices equals k's market cash
minus M_k (tested). With m = 1 the exchange therefore keeps the candidate with the best **net** cash and accepts
nothing if every candidate loses net of costs. Because children are single-period, an hour that clears below the
sell floor is dropped while the parent and the other children execute; the energy stays in the battery. If that
later makes a planned charge infeasible, the simulator clips the physical action. The clipped MWh are reported
below as an imbalance proxy.

Candidates, all built at the 12:00 gate from the same ex-ante fan and the same projected start SoC:
`lock` (cost-aware LP on P50), `early` / `late` (P50 shifted one hour earlier / later), `p10` / `p90` (the LP on
the fan tails as alternative price shapes), `one_cycle` (P50 with throughput <= 2 × E). Identical schedules are
submitted once. This is at most 6 exclusive blocks and about 25 children per day, inside the EPEX limits.

**ASSUMED:** price taker (a 1 MW family does not move the DE-LU price); no paradoxically rejected blocks; hourly
blocks cleared against the hourly mean of the 15-minute DA prices; no extra SAB fee (not in the public price list).
The outcome is applied at DA publication (about 12:57 D-1). That is not lookahead: the exchange decides with the
same prices, and every candidate was fixed at the gate.

## Harness

Same as v0.13.0–v0.17.0: 2025-11-01 → 2026-10-30, Energy-Charts DE-LU day-ahead (CC BY 4.0), 100 warm-up days,
gate 12:00 Europe/Berlin D-1, published information set, the stored ex-ante `lag1-res` ML fans replayed,
1 MW / 2 MWh, sourced ECC clearing fee, wear 5 €/MWh (**ASSUMED**). The lock reproduces **74,295 €**.
The **pre-declared** arm (fixed before the run) is all six candidates with m = 1.

## Results

| Arm | Net after wear + fee (€) | Market cash net of fee (€) | EFC | Accepted / none / one-sided | Candidate kept | Net loss days | Days ≠ lock | Imbalance proxy (MWh) | Δ net vs lock, €/day [90 % CI] |
|---|---:|---:|---:|---|---|---:|---:|---:|---|
| lock | 74,295 | 83,880 | 479.3 | - | - | 9 | - | - | - |
| lock only, m = 1 | 74,624 | 83,988 | 468.2 | 353 / 9 / 1 | lock 353 | 0 | 11 | 2.00 | +0.90 [+0.29, +1.73] |
| lock + early + late, m = 1 | 76,133 | 85,509 | 468.8 | 354 / 8 / 1 | lock 246, early 59, late 49 | 0 | 117 | 2.79 | +5.05 [+3.65, +6.07] |
| **all six, m = 1 (pre-declared)** | **78,065** | 87,180 | 455.7 | 355 / 7 / 1 | lock 131, p90 78, p10 51, early 36, late 30, one_cycle 29 | **0** | 230 | 3.62 | **+10.36 [+8.27, +12.83]** |
| all six, m = 0 | 77,786 | 87,577 | 489.6 | 361 / 1 / 1 | lock 130, p90 86, p10 55, early 41, late 38, one_cycle 11 | 6 | 231 | 6.77 | +9.59 [+7.36, +12.00] |

CI: 7-day moving-block bootstrap of the daily net (market cash − fee − ASSUMED wear), 400 draws, seed 0.
On market cash alone (no wear) the pre-declared arm is +9.07 [+6.98, +11.28] €/day, so unlike v0.17.0 the gain is
not just avoided wear. Pre-declared minus lock-only: +9.45 [+7.43, +11.84] €/day. Distinct candidates per day: 5.36
on average. Perfect-foresight oracle on the same window: 83,463 € net, so the capture rises from 89.0 % (lock) to
**93.5 %**.

## Reading

- **The choice is the gain.** With one candidate the product is a loss filter (+0.90 €/day, a bit more than v0.17.0
  because single-period children can drop a negative-price discharge hour). With three timing variants it is
  +5.05 €/day; with six it is +10.36 €/day. The lock was kept on only 131 of 355 accepted days.
- **Why it is not lookahead:** every candidate is fixed at 12:00 D-1 from the ex-ante fan; the exchange selects with
  the clearing prices, which is exactly what EUPHEMIA does with an exclusive group.
- **Why it may be optimistic:** the price-taker and no-PRB assumptions matter more here than for v0.17.0, because
  the selection exploits the clearing price itself. A large fleet submitting such families would move the prices it
  selects on. The SAB portfolio and any fee for it are not modelled. Dropped children caused 3.6 MWh of clipped
  physical actions in a year (imbalance proxy, not settled at reBAP here).
- m = 0 executes more cycles (EFC 489.6) and keeps 6 net-loss days; m = 1 is slightly better net and has none.

**Decision.** `exclusive_links` with the six candidates and m = 1 is the best paper result so far on the strictly
ex-ante harness and is the recommended variant **where an SAB portfolio is available**. The default policy stays
the price-taking lock, because it needs no SAB portfolio and does not rely on the coupling algorithm's selection.
Not real-money performance.

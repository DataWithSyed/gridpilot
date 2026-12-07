# Price-impact stress test of the lock and of Exclusive Links (v0.19.0)

**Paper trading only. No orders and no exchange connectivity. These figures are not real-money performance.**

Every earlier GridPilot result assumes a **price taker**: the 1 MW / 2 MWh unit does not move the DE-LU day-ahead price. v0.18.0 Exclusive Links (+10.36 €/day vs the lock) lets the exchange choose the cycle at the realised prices, which makes that assumption more important. This run stresses it.

## Set-up

- Same harness as RESULTS 5i-5o: 2025-11-01 → 2026-10-30, 12:00 D-1 gate, ex-ante `lag1-res` ML fans replayed from the v0.13.0 dump, sourced ECC fee, wear 5 €/MWh (ASSUMED), 100 warm-up days.
- **Slope proxy.** This is the within-day OLS slope of the hourly DA price on the TSO day-ahead residual-load forecast (load − wind − solar, published before the auction), after removing each day's mean. It is estimated only on the 24,840 hours **before** the window (2023-01-01 → 2025-10-31): **3.57 €/MWh per GW**. The in-window value is 4.00 and is reported only. This is a reduced-form **PROXY**, not an observed bid-curve slope. It includes neighbour flows through market coupling, forecast errors attenuate it, and one linear slope ignores the steep ends of the curve.
- **Impact model.** The simulated unit stands for one of N identical units bidding as one portfolio. Its net position q (MW, + = buy) moves the price by k·q, with k = slope × N. Every settled tick pays p + k·q, so the cash falls by exactly k·Σq² for a fixed dispatch (tested). The Exclusive Links family is cleared on **each alternative's own impacted prices**, because EUPHEMIA evaluates blocks against the curve that contains them. The exchange can therefore choose a smaller cycle or no cycle. The perfect-foresight (PF) oracle keeps its dispatch and is repriced, which is what the capture figures use.
- **Pre-declared headline:** xlinks all six candidates, m = 1, minus the lock at N = 1,000 MW with the central slope.
- The N sweep is also the slope sensitivity: N = 1,000 at 2 × slope is the same k as N = 2,000 at 1 × slope.

## Results

| Fleet N (MW) | k (€/MWh per MW) | Lock net (€) | Xlinks net, impact-aware (€) | Xlinks, taker choice repriced (€) | Xlinks − lock, €/day [90 % CI] | Lock net-loss days | Xlinks days with no cycle | Xlinks EFC | Lock impact cost (€) |
|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|
| 0 | 0 | 74,295 | 78,065 | 78,065 | +10.36 [+8.27, +12.83] | 9 | 7 | 455.7 | 0 |
| 1 | 0.0036 | 74,288 | 78,062 | 78,059 | +10.37 [+8.27, +12.83] | 9 | 7 | 455.6 | 6 |
| 100 | 0.357 | 73,666 | 77,474 | 77,471 | +10.46 [+8.34, +12.92] | 9 | 7 | 455.2 | 629 |
| 250 | 0.892 | 72,723 | 76,588 | 76,580 | +10.62 [+8.49, +13.04] | 9 | 7 | 451.3 | 1,571 |
| 500 | 1.783 | 71,152 | 75,006 | 75,094 | +10.59 [+8.24, +13.28] | 16 | 9 | 441.3 | 3,143 |
| **1,000** | **3.567** | **68,009** | **72,163** | 72,122 | **+11.41 [+8.99, +14.29]** | 25 | 13 | 431.6 | 6,285 |
| 2,000 | 7.133 | 61,724 | 66,790 | 66,180 | +13.92 [+11.28, +16.80] | 51 | 32 | 393.8 | 12,571 |

Net = cash at the impacted prices − fee − ASSUMED wear, per 1 MW / 2 MWh unit, for the whole window. CIs come from a 7-day moving-block bootstrap with 400 draws and seed 0.

## Reading

- **The price-taker assumption holds for a single 1 MW unit and for small fleets.** At N = 1 the impact costs 6 € per year. Up to about 100 MW it costs less than 1 % of the lock's net (−629 €).
- **It does not hold for a GW-scale portfolio.** At the pre-declared 1,000 MW the lock loses 8.5 % of its net (74,295 → 68,009 €) and Exclusive Links loses 7.6 % (78,065 → 72,163 €). At 2,000 MW the losses are 16.9 % and 14.4 %, and the lock has 51 net-loss days instead of 9.
- **The Exclusive Links advantage survives and grows.** It moves from +10.36 to +11.41 €/day at 1 GW and +13.92 €/day at 2 GW, and every CI excludes 0. Impact-aware clearing moves the choice towards the one-EFC candidate (29 → 41 → 58 days), rejects more days (7 → 13 → 32) and cuts throughput (455.7 → 393.8 EFC). The lock cannot adapt: its LP ignores its own impact.
- **This partly flatters Exclusive Links.** An impact-aware lock (a quadratic term k·q² in the LP) is the fair baseline and has not been tested yet. The growth of the gap is therefore an upper bound on what selection adds under impact.
- **Impact-aware clearing is not always better than repricing the price-taker choice.** It is +41 € at 1 GW and +610 € at 2 GW, but −88 € at 500 MW. The exchange maximises each day's surplus on its own, and a different choice changes the next day's starting SoC, so day-by-day optimality does not guarantee a better year.
- PF capture under the same repricing: lock 89.0 → 88.3 % (1 GW), xlinks 93.5 → 93.7 %.

## Assumptions and limits

Linear impact with one PROXY slope for all hours; no competitor reaction; the other storage already in the market is inside the historical prices; impact only on the day-ahead auction (no intraday); price taker otherwise as in v0.18.0 (no paradoxical rejection, hourly blocks vs the hourly-mean DA, no SAB fee); the PF oracle is not re-optimised for impact. Data: Energy-Charts / SMARD (CC BY 4.0).

Reproduce: `python packages/simulator/scripts/run_price_impact_sim.py` (14 replays, about 10 min, under 0.5 GB). Outputs: `price_impact_sim.json`, `price_impact_sim_daily_net.csv`, `price_impact_sim.png`.

![price impact](price_impact_sim.png)

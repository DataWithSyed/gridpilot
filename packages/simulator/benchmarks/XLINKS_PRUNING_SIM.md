# Causal Exclusive Links candidate pruning (v0.23.0, run 2026-12-20)

**Paper trading only.** No orders, no exchange connectivity. Window 2025-11-01 -> 2026-10-30 (364 delivery days), ex-ante ML fan (published info set), 1 MW / 2 MWh unit, sourced fees + ASSUMED wear 5 EUR/MWh, Energy-Charts / SMARD DE-LU day-ahead (CC BY 4.0). Same harness as v0.18.0-v0.22.0.

## Question

v0.22.0: ext13 (up to 13 candidates) beats the v0.18.0 six (all6). If a desk caps the family at **six** exclusive blocks, can it keep that gain by choosing the six causally?

## Rule (`gridpilot_forecast.xlinks_pruning.CausalCandidatePruner`, `SimConfig.xlinks_prune_top_m`)

adapt6 = lock + the 5 ext13 candidates with the highest trailing 28-day mean counterfactual clearing value. Each day's values come from a shadow clearing of the full ext13 pool, run only after that day's DA prices are published (12:57 D-1), so a selection at the 12:00 gate uses only earlier delivery days. Warm-up (first 7 scored days): pool priority order. Ties keep pool order; the lock is always kept.

Pre-declared before the run: PRIMARY N = 0 adapt6 - all6; secondary N = 0 adapt6 - ext13, N = 1,000 MW impact-aware adapt6 - all6. Daily net, 7-day moving-block bootstrap, 1000 draws, 95 %, seed 0.

## Results

| Arm | N (MW) | Net EUR/yr | EUR/day | Mean distinct alternatives |
|---|---|---|---|---|
| lock | 0 | 74,295 | 204.11 | - |
| all6 | 0 | 78,065 | 214.47 | 5.36 |
| ext13 | 0 | 78,752 | 216.35 | 9.12 |
| **adapt6** | 0 | **77,205** | **212.10** | 3.18 |
| adapt6_distinct (POST-HOC) | 0 | 78,056 | 214.44 | 5.51 |
| all6 | 1000 | 71,841 | 197.37 | 5.40 |
| adapt6 | 1000 | 71,359 | 196.04 | 4.48 |

| Comparison | Mean EUR/day | 95 % CI |
|---|---|---|
| **PRIMARY N=0 adapt6 - all6** | **-2.36** | [-4.02, -0.52] |
| N=0 adapt6 - ext13 | -4.25 | [-6.14, -2.45] |
| N=0 adapt6 - lock | +8.00 | [+6.01, +10.46] |
| N=0 ext13 - all6 (v0.22.0 reproduced) | +1.89 | [+1.44, +2.49] |
| N=1000 adapt6 - all6 | -1.33 | [-2.62, +0.30] |
| POST-HOC N=0 adapt6_distinct - all6 | -0.03 | [-0.43, +0.44] |
| POST-HOC N=0 adapt6_distinct - ext13 | -1.91 | [-2.54, -1.41] |

Diagnosis: two_cycle is always a duplicate of the lock, so under the pre-declared rule (duplicates inherit the copied schedule's value) it scored as high as the lock and wasted a slot on 356 of 363 days (mean 3.18 distinct alternatives submitted vs 5.36 for all6). POST-HOC, not a headline: with duplicates scored 0 (`xlinks_prune_dup_value="zero"`) adapt6_distinct - all6 is **-0.03 [-0.43, +0.44]** (null) and still -1.91 [-2.54, -1.41] below ext13; it mostly re-selects the all6 members (early 354, p90 342, late 313, p10 308 days). Reading: the ext13 gain comes from submitting *more* alternatives at once, not from picking better ones; a causal 28-day trailing mean cannot predict which extra candidate will win tomorrow.

Negative / null result, reported as is. Price taker ASSUMED at N = 0; slope PROXY at N = 1000; no paradoxically rejected blocks; no SAB fee.

![v0.23.0](xlinks_pruning_sim.png)

Reproduce: `PYTHONPATH=packages/simulator/src python packages/simulator/scripts/run_xlinks_pruning_sim.py` (about 6 min; needs the ML fan dump from `run_fan_calibration_sim.py`). Outputs: `xlinks_pruning_sim.json`, `xlinks_pruning_sim_daily_net.csv`, `xlinks_pruning_sim.png`.

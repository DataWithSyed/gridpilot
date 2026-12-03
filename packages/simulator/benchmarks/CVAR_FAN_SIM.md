# CVaR LP on the ML fan's own errors (paper only, v0.15.0, 2026-12-03)

Script: `packages/simulator/scripts/run_cvar_fan_sim.py`. Data: `cvar_fan_sim.json`, `cvar_fan_sim_daily_cash.csv`, `cvar_fan_sim.png`.
Prices: Energy-Charts / SMARD, CC BY 4.0. **Paper trading only. No real orders. Not real-money performance.**

Harness: same as v0.13.0/v0.14.0. The window is 2025-11-01 → 2026-10-30 (364 settled days), with the lock at 12:00 Europe/Berlin D-1, the published D-1 information set and 100 warm-up days. The fee is 0.015 €/MWh (sourced) and wear is 5 €/MWh (ASSUMED). The battery is 1 MW / 2 MWh. The stored ex-ante `lag1-res` ML fans are replayed for every arm.

The question comes from plan item 2: does a CVaR LP do better when its scenarios are the ML fan's own recent errors rather than raw price history?

- `history` (pre-0.15 behaviour): the last 60 realised daily price paths are mapped onto D.
- `fan_residual` (new): `P50(D) + (realised − P50)` over the last 60 *public* delivery days, by Berlin clock hour. This needs at least 10 such days; otherwise it falls back to `history`. That happened on 10 days, all at the start of the window.
- The LP is Rockafellar–Uryasev, maximising `E[cash] − λ·CVaR₅%(loss)`, with α = 5 % and 60 scenarios. **Pre-declared arm: `fan_residual`, λ = 2.** The other λ values are sensitivities.

| Arm | Net after wear + fee (€) | EFC | Mean of worst 5 % days (€/day) | Worst day (€) | Loss days (sum €) | Idle days | Δ vs lock €/day [90 % CI] |
|---|---:|---:|---:|---:|---:|---:|---|
| cost-aware P50 lock | 74,295 | 479 | 15.1 | −14.4 | 3 (−21) | 3 | — |
| history λ0 | 70,495 | 475 | 10.2 | −18.3 | 4 (−29) | 1 | −10.66 [−14.59, −5.65] |
| history λ2 | 65,769 | 462 | 16.3 | −18.5 | 1 (−18) | 1 | −24.37 [−31.21, −17.02] |
| fan_residual λ0 | **75,028** | 477 | 10.4 | −19.3 | 4 (−45) | 3 | **+1.90 [0.47, 4.27]** |
| fan_residual λ0.5 | 73,587 | 462 | 7.7 | −10.7 | 4 (−19) | 6 | −2.92 [−4.71, −0.85] |
| **fan_residual λ2** | 71,182 | 442 | −0.2 | −3.1 | 1 (−3) | 20 | **−10.57 [−12.93, −8.18]** |
| fan_residual λ5 | 68,595 | 427 | 0.0 | 0.0 | 0 (0) | 33 | −18.52 [−21.18, −15.37] |

The CIs use a 7-day moving-block bootstrap with 400 draws. "Idle" means |daily cash| < 1 €.

Paired fan_residual − history: **+12.56 [8.30, 16.70]** €/day at λ0 and **+13.79 [6.70, 20.47]** €/day at λ2.

Mean of the worst 5 % of days, pre-declared arm − lock: **−15.2 [−23.4, −8.2]** €/day.

## Findings

- **Scenario choice matters more than λ.** The fan-residual scenarios beat history scenarios by about 13 €/day at both λ values (CIs exclude 0). Centring the scenarios on the ML P50 keeps the forecast's information. History scenarios throw it away.
- **The risk-neutral fan-residual LP (λ0) slightly beats the P50 lock**, by +1.90 €/day (+733 € over the year; the CI excludes 0). The edge is small. It is a sensitivity arm, not the pre-declared one.
- **The pre-declared λ2 arm loses 10.57 €/day (−3,113 €/yr) versus the lock.** It cuts losing days from 3 to 1, the total loss from −21 € to −3 €, the worst day from −14.4 € to −3.1 €, and EFC from 479 to 442 (−8 %).
- **The tail metric did not improve: it got worse.** The mean of the worst 5 % of days falls from +15.1 to −0.2 €/day. The LP avoids losses mainly by sitting out (20 idle days versus 3). This turns the lock's small-but-positive tail days into zero days. In this harness the lock's daily losses were already tiny (3 days, −21 € in a year), so there was little downside left to buy down.
- Decision: the lock stays the default DA policy. `--cvar-scenarios fan_residual` replaces `history` as the recommended scenario set for anyone running `--policy cvar`. The default stays `history` for reproducibility of earlier results.

## Not done

The post-DA ID re-optimisation layer was **not** stacked on top. With the PROXY_ID_EQ_DA mid (no public ID series), re-optimising at 13:00 would trade against the same prices that settled the lock. It would overwrite the risk choice with a perfect-foresight DA re-solve, so the result would measure the proxy, not CVaR.

Reproduce (about 10 minutes on the shared box):

```bash
python packages/simulator/scripts/run_cvar_fan_sim.py
```

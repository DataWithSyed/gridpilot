# Cost-aware CVaR LP and return-vs-CVaR frontier (paper only)

A here-and-now daily schedule is chosen against causal price scenarios
with sourced `ExecutionCosts` inside every scenario cash path. The
Rockafellar–Uryasev LP maximises `E[cash] − λ CVaR_α(loss)` with
`α = 5%` (worst 5% tail). It never places real orders.

## Scenarios

The published run uses the last **60** completed Berlin days of realised
DA prices, hour-aligned onto tomorrow (strictly causal). This is a
climatology-of-paths assumption, not a fitted stochastic-volatility
model. Days with 23/25 hours are mapped by clock hour.

## Frontier (2025-11-01 → 2026-10-30, sourced fees, 8,736 h)

Out-of-sample: the locked plan is settled at the realised DA price.

| λ | Net EUR | Mean €/day | OOS CVaR₅% loss € |
| ---: | ---: | ---: | ---: |
| 0 | 69,622 | 191.27 | 18.56 |
| 0.5 | 68,905 | 189.30 | 11.47 |
| 1 | 67,864 | 186.44 | 9.09 |
| 2 | 66,718 | 183.29 | 6.34 |
| 5 | 63,743 | 175.12 | 6.68 |
| 10 | 61,178 | 168.07 | 4.21 |

Raising λ from 0 to 2 cuts OOS CVaR₅% from 18.56 to **6.34** for a
**2,904 EUR** drop in net cash. λ=10 reaches the lowest CVaR (4.21)
at 61,178 EUR. **λ=5 did not improve OOS CVaR versus λ=2** (6.68 vs
6.34) while giving up another ~3k EUR — the out-of-sample frontier is
not perfectly monotone.

These cash totals are **not** comparable to the published sourced
cost-aware ML path (65,473 EUR), which used a different forecast
(fundamentals + ML + CQR) and PaperAgent cycle clips. λ=0 here is an
expected-value LP on 60 historical paths, not that ML agent.

Reproduce:

```bash
python packages/forecast/scripts/run_cvar_frontier.py --costs sourced
```

Code: `gridpilot_forecast.cvar_lp.solve_day_lp_cvar`. Results:
[`packages/forecast/results/CVAR_FRONTIER.md`](../packages/forecast/results/CVAR_FRONTIER.md).
Paper trading only.

## v0.15.0: scenarios from the ML fan's own errors (2026-12-03)

Inside the tick simulator, `SimConfig(cvar_scenarios="fan_residual")` (CLI `--cvar-scenarios fan_residual`) builds each scenario as `P50(D) + (realised − P50)` for one of the last 60 delivery days whose prices are already public at the gate. It maps them by Berlin clock hour, using `gridpilot_forecast.cvar_lp.fan_residual_scenarios`. When fewer than 10 such days exist, it falls back to `history`, and the run JSON logs this under `cvar_log`. The default stays `history`.

Result on the ex-ante `lag1-res` ML path, 2025-11-01 → 2026-10-30 (full table in [`CVAR_FAN_SIM.md`](../packages/simulator/benchmarks/CVAR_FAN_SIM.md)):

- At λ2, fan_residual makes 71,182 € versus 65,769 € for history (+13.79 [6.70, 20.47] €/day). At λ0, fan_residual makes 75,028 € versus 74,295 € for the P50 lock (+1.90 [0.47, 4.27] €/day).
- The pre-declared λ2 arm still loses −10.57 [−12.93, −8.18] €/day versus the lock. It cuts loss days 3 → 1 and the worst day −14.4 → −3.1 €. The worst-5 %-days mean falls 15.1 → −0.2 €/day because the LP idles on 20 days. λ = 5 idles on 33 days and loses −18.52 €/day.

**Why the ID re-opt layer is not stacked on top.** The only intraday price in this repo is the PROXY_ID_EQ_DA label: ID mid = realised DA. A 13:00 D-1 re-optimisation against that proxy is a perfect-foresight DA re-solve. It would replace whatever the CVaR LP locked, so a "CVaR + ID" arm would measure the proxy, not the risk choice. This waits for a public ID index.

```bash
gridpilot-sim run --policy cvar --cvar-scenarios fan_residual --cvar-lambda 0 \
  --forecast ml --info-set published --fundamentals-vintage lag1-res
```
Paper trading only.

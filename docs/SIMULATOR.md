# GridPilot real-time paper simulator

**Paper trading only.** This package replays or synthesises day-ahead prices and feeds the GridPilot agent with information that would have been available at each moment. It does **not** connect to an exchange, does **not** place or route orders, and its P&L is **not** real-money performance.

## What a buyer can demonstrate

- Tick-by-tick replay of historical DE-LU day-ahead prices (Energy-Charts / SMARD, CC BY 4.0) or **clearly labelled synthetic** scenario packs, at adjustable speed (`--speed 1`, `60`, `1000`; `0` = as fast as possible).
- Day-ahead **gate closure at 12:00 Europe/Berlin (CET/CEST) on D-1**. The schedule for delivery day D is locked then, on a forecast built from history **strictly before** that instant. Realised D prices are used only for settlement. There is **no lookahead**.
- The same paper agent loop used in the rest of the project: hour-of-day P10/P50/P90 fan, **cost-aware LP** with the **sourced** fee preset (ECC DA clearing 0.015 €/MWh, DA slippage 0, degradation still ASSUMED 5 €/MWh — see [`docs/fees.md`](fees.md)), battery SoC / power / efficiency / cycle limits, and a drawdown **kill switch**.
- Paper fills update SoC and cumulative **gross and net** P&L against a threshold baseline and a **labelled perfect-foresight oracle** (the oracle *does* use lookahead; the agent never sees it).
- Live Streamlit dashboard (price, forecast fan, SoC, decisions, P&L, risk / kill-switch events) plus a JSON/CSV run and an exportable HTML/PNG demo report.
- Deterministic **seeded** synthetic runs; scenario packs: `normal`, `price_spike`, `negative_prices`, `data_outage`, `forecast_failure`.

## Agent policies

`--policy` selects what is locked at 12:00 Europe/Berlin on D-1 (paper only):

| Policy | Behaviour |
| --- | --- |
| `cost_aware` (default) | Cost-aware LP on the climatology P50 path (original behaviour). |
| `quantile_bids` | P10/P50/P90 SDAC-style curves, cleared at the realised price with partial acceptance. |
| `water_value_bids` | Same fan width, limits centred on remaining-day water-value reservations (intra-day, no terminal SoC). |
| `cvar` | Cost-aware CVaR LP on the last 60 causal daily paths (`--cvar-lambda`, default 2). |
| `id_reopt` | Lock the cost-aware DA plan at gate closure, then re-optimise at 13:00 D-1 once DA prices are public. ID mid is the **PROXY_ID_EQ_DA** label (Energy-Charts has no public ID series). Tick cash still uses the DA fee preset. |

See [`docs/BIDDING.md`](BIDDING.md), [`docs/INTRADAY.md`](INTRADAY.md), [`docs/CVAR.md`](CVAR.md) for the 12-month backtests and honest limitations.

```bash
gridpilot-sim run --scenario normal --policy cvar --cvar-lambda 2 --seed 0
```

## Warranty budget and fidelity fixes (v0.10.0, 2026-11-21)

New `run` options (paper only):

| Option | Meaning |
| --- | --- |
| `--efc-budget none\|flat\|bank\|shadow` | Causal warranty budget for the `cost_aware` LP (`EfcBudget`); refused for the other policies, because bid clearing / ID re-opt would not respect a day cap. |
| `--efc-lambda-max 5` | Shadow mode: maximum extra wear addend (€/MWh); 5 is the v0.9.0 out-of-sample pick. |
| `--warranty-units 365`, `--warranty-daily-max 2` | ASSUMED warranty terms. |
| `--warranty-basis efc\|nameplate_discharge`, `--warranty-reset none\|annual` | Contract form (see `docs/DEGRADATION.md`). |
| `--forecast climatology\|rolling90` | Demo expanding climatology (default) or the causal rolling 90-day hour-of-day quantiles used by the batch backtests. |
| `--start`, `--end`, `--warmup-days N` | Historical window; warm-up days are visible to the forecaster only and are never traded. |
| `--gate-soc` | Plan D+1 from the SoC at gate closure (pre-0.10 behaviour). By default, D+1 is planned from the SoC that the locked D plan reaches at midnight. |

At each gate closure the budget is replayed over the delivery days scheduled so far. Delivered days count with their realised throughput. The current day counts with its realised hours plus the locked plan for the hours still to come. All of this is known at 12:00 D-1. The run JSON gets a `warranty_budget` block with the daily units and the allocation log.

Fixes: the plan for D+1 no longer replaces the rest of day D at 12:00 (before, afternoon and evening hours were never traded); D+1 is planned from the projected midnight SoC; simultaneous charge/discharge is netted as in the backtests (a full historical year used to crash). With `--forecast rolling90 --warmup-days 100` the simulator reproduces the batch backtest within 0.3–0.7 % on 2025-11-01 → 2026-10-30 ([`EFC_BUDGET_SIM.md`](../packages/simulator/benchmarks/EFC_BUDGET_SIM.md)).

```bash
gridpilot-sim run --scenario historical --start 2025-11-01 --end "2026-10-30 23:00" --warmup-days 100 \
  --forecast rolling90 --efc-budget bank        # paper only; needs the Energy-Charts cache
```

## How to run

From the umbrella repo root:

```bash
pip install -e ".[dev,ui]"
gridpilot-sim run --scenario normal --speed 0 --seed 0
gridpilot-sim run --scenario price_spike --speed 1000 --seed 1
gridpilot-sim run --scenario historical --speed 0          # uses the Energy-Charts cache if present
gridpilot-sim dashboard                                   # Streamlit UI of the last run
./packages/simulator/scripts/quickstart.sh
```

Docker (one command, still paper-only):

```bash
docker build -t gridpilot-sim -f packages/simulator/Dockerfile .
docker run --rm -p 8502:8502 gridpilot-sim
```

## Honest limitations

| Topic | What is true |
| --- | --- |
| Money | **Paper P&L only.** Never a claim of live or real-money performance. |
| Connectivity | No EPEX, ECC, TSO, or broker API. No order tickets. |
| Market | **Day-ahead only.** No continuous intraday, no SIDC IDAs, no imbalance (reBAP) cash-out. |
| Fees | The default preset is the **sourced** catalog in [`docs/fees.md`](fees.md): ECC clearing 0.015 €/MWh is official; the current EPEX trading fee is **not** in the public Price List Guide (omitted — lower bound); degradation **5 €/MWh is still ASSUMED**; fixed membership fees are disclosed but not amortised. |
| Forecast | Default demo forecast is a causal hour-of-day climatology with residual P10/P90, not the full walk-forward ML used in the 12-month backtest (that model is heavier). |
| Gate closure | 12:00 Europe/Berlin on D-1 is the SDAC gate time used here. Exact publication timestamps of historical DA prices are not simulated minute-by-minute. |
| Battery | Same illustrative 1 MW / 2 MWh, η 0.95/0.95, SoC 5–95% assumptions as the rest of GridPilot. |
| Synthetic data | `normal`, `price_spike`, `negative_prices`, `data_outage`, and `forecast_failure` are **synthetic and labelled**. Do not present them as market results. |

If you are evaluating this as a product demo, treat it as a **research and sales sandbox** for the agent loop, not as a trading system that is ready to send orders.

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
| `cvar` | Cost-aware CVaR LP on 60 causal scenarios (`--cvar-lambda`, default 2). `--cvar-scenarios history` (default) uses the last 60 realised daily paths. `--cvar-scenarios fan_residual` (v0.15.0) uses the forecast P50 for D plus the last 60 public daily forecast errors, by clock hour, and falls back to `history` when there are fewer than 10. See [`CVAR.md`](CVAR.md). |
| `anchored_bids` | (v0.16.0) The locked cost-aware P50 plan bid with fan-scaled limits: charge ≤ P50 + k (P90 − P50), discharge ≥ P50 − k (P50 − P10). `--anchored-shade <k>` fixes k (`inf` = the lock). `--anchored-shade learned` (default) chooses k at each gate from the replayed fills of the last 60 public delivery days. Negative result on the 12-month harness: see RESULTS 5m. |
| `spread_blocks` | (v0.17.0) The locked cost-aware P50 plan as one SDAC linked block family per day: parent BUY on the charge hours, child SELL on the discharge hours, fill-or-kill. It clears at DA publication against the realised prices (price taker, no paradoxical rejection ASSUMED). The cycle executes only if its cash covers `--spread-margin` × (fee + slip + wear) × throughput and the discharge VWAP ≥ 0. One-sided days keep the lock. See RESULTS 5n. |
| `exclusive_links` | (v0.18.0) Up to six candidate cycles per day (lock P50, P50 shifted ±1 h, LPs on P10 / P90, one-EFC cap; `--xlinks-candidates`) submitted as one EPEX Exclusive Links family: exclusive BUY parent per candidate, single-period SELL children per discharge hour. At DA publication the valid alternative with the largest surplus is kept (price taker, no paradoxical rejection ASSUMED); `--spread-margin` sets the required net margin. One-sided days keep the lock. See RESULTS 5o. |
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
| `--forecast climatology\|rolling90` (v0.12.0: also `ml`) | Demo expanding climatology (default) or the causal rolling 90-day hour-of-day quantiles used by the batch backtests. |
| `--start`, `--end`, `--warmup-days N` | Historical window; warm-up days are visible to the forecaster only and are never traded. |
| `--gate-soc` | Plan D+1 from the SoC at gate closure (pre-0.10 behaviour). By default, D+1 is planned from the SoC that the locked D plan reaches at midnight. |

At each gate closure the budget is replayed over the delivery days scheduled so far. Delivered days count with their realised throughput. The current day counts with its realised hours plus the locked plan for the hours still to come. All of this is known at 12:00 D-1. The run JSON gets a `warranty_budget` block with the daily units and the allocation log.

Fixes: the plan for D+1 no longer replaces the rest of day D at 12:00 (before, afternoon and evening hours were never traded); D+1 is planned from the projected midnight SoC; simultaneous charge/discharge is netted as in the backtests (a full historical year used to crash). With `--forecast rolling90 --warmup-days 100` the simulator reproduces the batch backtest within 0.3–0.7 % on 2025-11-01 → 2026-10-30 ([`EFC_BUDGET_SIM.md`](../packages/simulator/benchmarks/EFC_BUDGET_SIM.md)).

```bash
gridpilot-sim run --scenario historical --start 2025-11-01 --end "2026-10-30 23:00" --warmup-days 100 \
  --forecast rolling90 --efc-budget bank        # paper only; needs the Energy-Charts cache
```

## ML forecast and information set (v0.12.0, 2026-11-29)

| Option | Meaning |
| --- | --- |
| `--forecast ml` | The published ML ensemble (LEAR-lite + quantile GBM with Energy-Charts TSO day-ahead fundamentals, rolling CQR, 90-day lookback, weekly refits) via `gate_forecast.MLGateForecaster`. Historical scenario only; needs the Energy-Charts cache. |
| `--info-set strict\|published` | Prices visible at the 12:00 D-1 gate: `strict` = delivery hours before the gate tick (pre-0.12 default); `published` = all of D-1, whose DA prices were public since ~12:45 on D-2. Hours of D are never visible (asserted). `ml` requires `published`, because its features need the complete D-1 day. |

On 2025-11-01 → 2026-10-30 (100 warm-up days, sourced fee, wear 5 €/MWh ASSUMED) the ML lock earns **79,130 €** net after wear and fee, 94.8 % of the perfect-foresight oracle (83,463 €), against **60,183 €** (rolling 90, strict; reproduces v0.10.0 to the cent) and **60,371 €** (rolling 90, published). ML − rolling 90: **+52.60 [41.45, 64.47] €/day**. Seeing all of D-1 adds only +0.52 [0.07, 1.09] €/day. Full table: [`ML_FORECAST_SIM.md`](../packages/simulator/benchmarks/ML_FORECAST_SIM.md).

Why this is above the batch ML path (65,473 €): the batch strategy re-solves the LP every hour of D with the realised current-hour price pinned. `scripts/diag_batch_reopt.py` re-runs the same batch harness with one solve per day: **78,762 €** (472 cycles) vs 65,473 € hourly (411 cycles). A day-ahead schedule cannot be re-solved inside D, so the gate-closure lock is the more faithful number; the batch figure stays published and labelled. The diagnostic JSON is from the 2026-11-28 run (about 80 min, single core); its hourly arm reproduces the published 65,473.16 € exactly.

Fixes in 0.12.0: calendar (DST-safe) delivery days at gate closure (23- and 25-hour days are planned in full; no published number moved), and the post-run drawdown check no longer marks full-year runs `killed` when no trade was blocked (`risk.net_drawdown_breached` reports the post-run check).

```bash
gridpilot-sim run --scenario historical --start 2025-11-01 --end "2026-10-30 23:00" --warmup-days 100 \
  --forecast ml --info-set published      # paper only; ~6-12 min, needs the Energy-Charts cache
python packages/simulator/scripts/run_ml_forecast_sim.py   # all four arms, ~15-25 min, < 1.5 GB
```

Caveat: day-ahead wind and solar TSO forecasts are due by 18:00 D-1 (Reg. (EU) 543/2013 Art. 14(1)(d) with 14(2)(d)) and the cache holds the latest revision, so the ML arm may use more information than a bidder had at 12:00 (see [`METHODOLOGY.md`](METHODOLOGY.md)).

**v0.13.0 - fundamentals vintages.** `--fundamentals-vintage latest|lag1-res|lag1-all|none` (with `--forecast ml`): `lag1-res` replaces the wind/solar forecasts for D with those issued for D-1 (published by 18:00 on D-2), `lag1-all` lags the load forecast too, `none` runs the ML ensemble on prices only. `python packages/simulator/scripts/run_fundamentals_vintage_sim.py` runs all four arms (~11 min, < 0.3 GB) and writes [`benchmarks/FUND_VINTAGE_SIM.md`](../packages/simulator/benchmarks/FUND_VINTAGE_SIM.md): latest 79,130 € / lag1-res 74,295 € / lag1-all 72,556 € / price-only 74,475 €.

**v0.14.0 - fan replay and calibration.** `SimConfig(forecast="precomputed", precomputed_fans={day: DataFrame[p10, p50, p90]})` replays stored fans (used so calibration arms do not refit the ML model). `--fan-calibration quantile_tracking` (`--fan-calibration-lr`, default 48 €/MWh per scored day) widens or narrows each tail causally: the margins are fixed at each gate, and a delivery day is scored once its prices are public (all of D-1 at the 12:00 D-1 gate). P50 is never changed, so `cost_aware` P&L is unchanged by construction. `python packages/simulator/scripts/run_fan_calibration_sim.py` (~1 ML run + 12 replays, ~8 min, < 0.3 GB) writes [`benchmarks/FAN_CALIBRATION_SIM.md`](../packages/simulator/benchmarks/FAN_CALIBRATION_SIM.md): coverage 74.8 % → 79.4 %, no P&L gain for quantile or water-value bids (CIs include 0).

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
| Forecast | Default demo forecast is a causal hour-of-day climatology with residual P10/P90. Since v0.12.0 `--forecast ml` runs the walk-forward ML ensemble (historical scenario only, slower); its fundamentals carry the publication-time caveat above. |
| Gate closure | 12:00 Europe/Berlin on D-1 is the SDAC gate time used here. Exact publication timestamps of historical DA prices are not simulated minute-by-minute. |
| Battery | Same illustrative 1 MW / 2 MWh, η 0.95/0.95, SoC 5–95% assumptions as the rest of GridPilot. |
| Synthetic data | `normal`, `price_spike`, `negative_prices`, `data_outage`, and `forecast_failure` are **synthetic and labelled**. Do not present them as market results. |

If you are evaluating this as a product demo, treat it as a **research and sales sandbox** for the agent loop, not as a trading system that is ready to send orders.

## Own-volume price impact (v0.19.0)

`SimConfig(price_impact_eur_mwh_per_mw=k)` / `gridpilot-sim run --price-impact K` drops the price-taker assumption. With k > 0 every settled tick pays p + k·q (q = net bought MW), for the agent, the threshold baseline and the PF oracle (repriced, not re-optimised). The P&L uses the action columns `price_eff` / `th_price_eff` / `pf_price_eff`. Under `exclusive_links`, each alternative is cleared at its own impacted prices. k = slope × fleet MW. `gridpilot_forecast.price_impact.within_day_slope` estimates a PROXY slope from the DA price and the TSO residual-load forecast (3.57 €/MWh per GW before the 12-month window). Default 0 = price taker; every earlier result is unchanged. See RESULTS 5p and `benchmarks/PRICE_IMPACT_SIM.md`.


## Exclusive Links candidate presets (v0.22.0)

`SimConfig(policy="exclusive_links", xlinks_candidates="ext13")` or `gridpilot-sim run --policy exclusive_links --xlinks-candidates ext13` (presets all6 (default), shift, quantile, vol, ext13, or a comma list; lock always first). Benchmark: `PYTHONPATH=packages/simulator/src python packages/simulator/scripts/run_xlinks_candidates_sim.py` (9 replays, about 8 min).

## Causal candidate pruning (v0.23.0)

`SimConfig(policy="exclusive_links", xlinks_candidates="ext13", xlinks_prune_top_m=6)` submits the lock plus the 5 candidates with the highest trailing `xlinks_prune_window` (28) day mean counterfactual value. The full pool is shadow-cleared only after each day's DA publication, so selections use past days only; the first `xlinks_prune_min_days` (7) scored days use pool order. `xlinks_prune_dup_value="zero"` scores duplicate schedules 0 (post-hoc fix). The log is in `result["exclusive_links"]["prune"]`. Paper only; see `XLINKS_PRUNING_SIM.md`.


## Previous-year re-test of the candidate menu (v0.24.0)

`python packages/simulator/scripts/run_xlinks_oos_sim.py` replays lock / all6 / ext13 (and shift / quantile / vol at N = 0) on 2024-11-01 -> 2025-10-30 from the previous-year ML fan dump `results/dumps/ml_lag1res_raw_fans_prev.json` (9 replays, about 7 min) and compares with `xlinks_candidates_sim.json`. The impact slope PROXY is fitted only on data before that window. Paper only; see `XLINKS_OOS_SIM.md`.


## Dropped-child-aware candidates (v0.25.0)

`SimConfig(policy="exclusive_links", xlinks_candidates="ext13", xlinks_dropped_child_aware=True)` or `gridpilot-sim run --policy exclusive_links --xlinks-candidates ext13 --xlinks-dropped-child-aware`. Each candidate whose plan has a net discharge hour where its own ex-ante path is below `spread_sell_floor` is re-solved on that path with `forbid_discharge_at` set to those hours (iterated if new below-floor discharge hours appear). The per-day log lists the replanned candidates under `dropped_child_aware`. Default off. Benchmark: `PYTHONPATH=packages/simulator/src python packages/simulator/scripts/run_xlinks_dropped_child_sim.py` (14 replays, about 17 min). Paper only; see `XLINKS_DROPPED_CHILD_SIM.md`.

# packages/simulator

Real-time **paper** market replay for GridPilot. No exchange connectivity and no real orders.

```bash
# from the umbrella repo root
pip install -e ".[dev,ui]"
gridpilot-sim run --scenario normal --speed 0 --seed 0
gridpilot-sim dashboard
# or: ./packages/simulator/scripts/quickstart.sh
```

Historical year with a warranty EFC budget (v0.10.0; needs the Energy-Charts cache from `packages/forecast/scripts/fetch_fundamentals.py`):

```bash
gridpilot-sim run --scenario historical --start 2025-11-01 --end "2026-10-30 23:00" --warmup-days 100 \
  --forecast rolling90 --efc-budget bank
python packages/simulator/scripts/run_efc_budget_sim.py   # 7-arm benchmark -> benchmarks/EFC_BUDGET_SIM.md
```

See [`docs/SIMULATOR.md`](../../docs/SIMULATOR.md) for the buyer-facing summary and honest limitations.


## Documentation

Part of the [GridPilot umbrella](../../README.md). Guides, methods, and measured paper results: [`docs/index.md`](../../docs/index.md). Paper trading only — no exchange connectivity and no real-money claims.

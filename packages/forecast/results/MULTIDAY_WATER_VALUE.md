# Inter-day water value (48-h receding horizon), paper only

Window 2025-11-01 → 2026-10-30 (364 days, 8736 h). Gate closure 12:00 Europe/Berlin on D-1.
Forecast: Causal 90-day hour-of-day climatology P10/P50/P90; D+1 proxy = same climatology P50 on D+1 hours. Costs: sourced preset (fee 0.015 / slippage 0.0 / degradation 5.0 €/MWh). Battery 1 MW / 2 MWh.

| Policy | Paper cash (€) | Cycles | End SoC |
|---|---|---|---|
| `schedule` | 60,379 | 458 | 0.05 |
| `schedule_48h` | 60,349 | 458 | 0.05 |
| `water_value_bid` | 30,675 | 212 | 0.05 |
| `water_value_bid_48h` | 30,689 | 178 | 0.05 |
| `schedule_oracle48` | 56,613 | 471 | 0.05 |
| `water_value_bid_oracle48` | 31,298 | 192 | 0.05 |

Block-bootstrap (7-day blocks, 400 draws) mean daily difference:

- 48-h lock vs 24-h lock: -0.08 €/day, 90% CI [-0.25, 0.00] — not significant
- 48-h water-value bids vs 24-h water-value bids: +0.04 €/day, 90% CI [-1.79, 1.81] — not significant
- 48-h water-value bids vs 24-h lock: -81.57 €/day, 90% CI [-98.61, -61.21] — worse
- 48-h water-value bids vs 48-h lock: -81.49 €/day, 90% CI [-98.61, -61.12] — worse
- ORACLE 48-h lock (realised D+1) vs 24-h lock: -10.35 €/day, 90% CI [-18.81, -4.24] — worse
- ORACLE 48-h water-value bids (realised D+1) vs 24-h water-value bids: +1.71 €/day, 90% CI [-0.56, 3.84] — not significant

Mean last-hour water value: 24-h 0.00 vs 48-h 112.98 €/MWh.
Mean end-of-day SoC: lock 24-h 0.050 vs 48-h 0.050; days ending above the SoC floor 0.0% vs 0.0%.
Stored energy at window end, marked at last P50 mean × η_d (not in cash): schedule -0 €, schedule_48h -0 €, water_value_bid 0 €, water_value_bid_48h 0 €, schedule_oracle48 -0 €, water_value_bid_oracle48 0 €.

`*_oracle48` rows use realised D+1 prices (ORACLE, upper bound only; 1 day(s) fell back to the climatology proxy).

Paper trading only; no orders are sent anywhere. Climatology fan only (no ML walk-forward in this run). Not comparable to the published cost-aware ML 65,473 € path.

# Forecast correction in the main simulator (v0.30.0)

Paper trading only. No exchange connectivity and no real orders.

Enable the correction with:

\`\`\`bash
gridpilot-sim run --scenario historical --cache packages/forecast/data/cache/<file>.csv \
  --forecast-correction hourly
\`\`\`

or set \`SimConfig(forecast_correction="hourly")\`. The default is \`"none"\`.

At each gate closure (12:00 Europe/Berlin on D-1), \`gridpilot_forecast.forecast_correction.ForecastCorrector\`
measures actual price minus the **original** P50 on the previous 60 calendar days. It uses only days earlier than the
delivery day whose prices are fully visible under the simulator's information set. A day with a missing price is
skipped. With fewer than 10 scored days, the original forecast is used unchanged.

| mode | correction |
|---|---|
| \`hourly\` | mean error for each Europe/Berlin clock hour; the two 02:00 hours of the autumn DST day are averaged |
| \`shape\` | hourly correction recentred to leave the day's mean forecast unchanged |
| \`level\` | mean of the daily mean errors, applied equally to every hour |

The same correction is added to P10, P50 and P90 after optional fan calibration. The locked LP, bid policies and
Exclusive Links candidates therefore all plan on the corrected fan. Settlement always uses realised prices.
\`forecast_correction_weight\` (0–1) scales the correction. \`forecast_correction_history\` can supply earlier days
as DataFrames with \`p50\` and \`actual\` columns.

This differs slightly from the standalone v0.28.0/v0.29.0 studies, which averaged 20 sampled days out of 60 and
imposed daily-cyclic state of charge. Here every complete day in the window is used and the battery carries charge
across midnight.

## Reproduce

\`\`\`bash
python packages/simulator/scripts/run_forecast_correction_sim.py
\`\`\`

The script needs the stored ML forecast dumps (lag1-res) produced for the earlier multi-year studies; see
\`packages/simulator/scripts/run_xlinks_multiyear_sim.py\` and \`run_fan_calibration_sim.py\`.
Results: [FORECAST_CORRECTION_SIM.md](../packages/simulator/benchmarks/FORECAST_CORRECTION_SIM.md) and
[RESULTS 5aa](RESULTS.md#5aa-forecast-correction-in-the-main-simulator-2027-01-01-v0300).

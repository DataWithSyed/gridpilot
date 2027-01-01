"""CLI: gridpilot-sim run | dashboard | report. Paper trading only."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _umbrella() -> Path:
    # packages/simulator/src/gridpilot_simulator/cli.py → repo root is parents[4]
    here = Path(__file__).resolve()
    for cand in here.parents:
        if (cand / "packages" / "core" / "src").exists() and (cand / "pyproject.toml").exists():
            return cand
    return here.parents[4]


def _prepare() -> Path:
    root = _umbrella()
    sys.path.insert(0, str(root / "packages"))
    from _srcpaths import add_src_paths

    add_src_paths(root)
    return root


def main(argv: list[str] | None = None) -> None:
    root = _prepare()
    from gridpilot_simulator.engine import SimConfig, run_simulation
    from gridpilot_simulator.report import write_reports
    from gridpilot_simulator.scenarios import SCENARIOS, load_scenario

    p = argparse.ArgumentParser(
        description="GridPilot paper market simulator (no real orders)."
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="Replay a scenario tick by tick")
    run.add_argument("--scenario", default="normal", help=f"One of: {', '.join([*SCENARIOS, 'historical'])}")
    run.add_argument("--speed", type=float, default=0.0, help="Sim seconds per wall second (0=as fast as possible). e.g. 1, 60, 1000")
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--days", type=int, default=7)
    run.add_argument("--out", type=Path, default=None)
    run.add_argument("--cache", type=Path, default=None, help="Hourly DE-LU cache for --scenario historical")
    run.add_argument("--policy", default="cost_aware", choices=("cost_aware", "quantile_bids", "water_value_bids", "cvar", "id_reopt", "anchored_bids", "spread_blocks", "exclusive_links"),
                    help="Agent policy locked at gate closure (paper only)")
    run.add_argument("--cvar-lambda", type=float, default=2.0)
    run.add_argument("--cvar-scenarios", default="history", choices=("history", "fan_residual"),
                     help="CVaR scenario set: realised-price history (default) or forecast P50 + its own past errors (v0.15.0)")
    run.add_argument("--spread-margin", type=float, default=1.0,
                     help="spread_blocks: execute the linked charge/discharge family only if its cash covers "
                          "this multiple of (fee + slippage + wear) x throughput (v0.17.0; also exclusive_links)")
    run.add_argument("--xlinks-candidates", default="lock,early,late,p10,p90,one_cycle",
                     help="exclusive_links: preset (lock, all6, shift, quantile, vol, ext13; v0.22.0) or comma list of candidates "
                          "(lock always first; max 24 per EPEX family); one Exclusive Links family, the exchange keeps "
                          "at most one (v0.18.0)")
    run.add_argument("--xlinks-dropped-child-aware", action="store_true",
                     help="exclusive_links: re-optimise candidates that discharge in hours where their own ex-ante path "
                          "is below the sell floor, forbidding discharge there (v0.25.0; default off)")
    run.add_argument("--xlinks-scenario-drop-threshold", type=float, default=None,
                     help="exclusive_links: also forbid discharge in candidate hours whose fan-residual scenario "
                          "probability of a price below the sell floor is >= this threshold (v0.27.0; default off)")
    run.add_argument("--forecast-correction", choices=["none", "hourly", "shape", "level"], default="none",
                     help="causal rolling forecast-bias correction before planning, learned from the last 60 days "
                          "(v0.30.0; default off)")
    run.add_argument("--forecast-correction-days", type=int, default=60,
                     help="lookback in calendar days for --forecast-correction")
    run.add_argument("--forecast-correction-weight", type=float, default=1.0,
                     help="fraction of the estimated forecast correction to apply, 0 to 1")
    run.add_argument("--price-impact", type=float, default=0.0,
                     help="Own-volume price impact k, EUR/MWh per MW of net position (slope x fleet MW; 0 = price taker; v0.19.0)")
    run.add_argument("--impact-aware-planning", action="store_true",
                     help="Plan the lock and Exclusive Links candidates against the same own impact k (v0.20.0)")
    run.add_argument("--anchored-shade", default="learned",
                     help="anchored_bids: fan-scaled limit shade k (number >= 0, 'inf' = lock) or 'learned' (v0.16.0)")
    run.add_argument("--start", default=None, help="Historical window start (Europe/Berlin date), e.g. 2025-11-01")
    run.add_argument("--end", default=None, help="Historical window end, e.g. '2026-10-30 23:00'")
    run.add_argument("--efc-budget", default="none", choices=("none", "flat", "bank", "shadow"),
                     help="Warranty EFC budget for the cost_aware LP (paper only; ASSUMED warranty terms)")
    run.add_argument("--efc-lambda-max", type=float, default=5.0, help="Shadow mode: max extra wear addend (€/MWh)")
    run.add_argument("--warranty-units", type=float, default=365.0, help="ASSUMED warranty units per year")
    run.add_argument("--warranty-daily-max", type=float, default=2.0, help="ASSUMED warranty units per day")
    run.add_argument("--warranty-basis", default="efc", choices=("efc", "nameplate_discharge"))
    run.add_argument("--warranty-reset", default="none", choices=("none", "annual"))
    run.add_argument("--forecast", default="climatology", choices=("climatology", "rolling90", "ml"),
                     help="Agent forecast: expanding climatology (demo default), causal rolling 90-day hour-of-day quantiles, "
                          "or the ML ensemble with TSO day-ahead fundamentals + rolling CQR (historical scenario only; implies --info-set published)")
    run.add_argument("--info-set", default=None, choices=("strict", "published"),
                     help="Prices visible at gate closure: strict = before the gate tick (default), published = whole D-1 (public since ~12:45 D-2)")
    run.add_argument("--fundamentals-vintage", default="latest", choices=("latest", "lag1-res", "lag1-all", "none"),
                     help="--forecast ml only: latest = cached TSO forecasts (v0.12.0); lag1-res = wind/solar forecasts "
                          "issued for D-1 (public at the 12:00 gate); lag1-all = load lagged too; none = price-only ML")
    run.add_argument("--fan-calibration", default="none", choices=("none", "quantile_tracking"),
                     help="v0.14.0: causal online calibration of the P10/P90 tails at gate closure (P50 unchanged)")
    run.add_argument("--fan-calibration-lr", type=float, default=48.0,
                     help="Quantile-tracking step, EUR/MWh per scored delivery day (tool choice; default 48)")
    run.add_argument("--warmup-days", type=int, default=0, help="Historical: days before --start visible to the forecaster only")
    run.add_argument("--gate-soc", action="store_true",
                     help="Plan D+1 from the SoC at gate closure (pre-0.10 behaviour) instead of the projected midnight SoC")

    sub.add_parser("dashboard", help="Launch the Streamlit dashboard")
    rep = sub.add_parser("report", help="Rebuild HTML/PNG from a sim_run.json")
    rep.add_argument("json_path", type=Path)
    rep.add_argument("--out", type=Path, default=None)

    args = p.parse_args(argv)
    if args.cmd == "dashboard":
        _launch_dashboard(root)
        return
    if args.cmd == "report":
        data = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        # report() expects a light summary; skip actions DataFrame rebuild if present as records
        import pandas as pd
        if "actions" in data and isinstance(data["actions"], list):
            data["actions"] = pd.DataFrame(data["actions"])
        if "equity" in data:
            data["equity"] = {k: pd.Series(v) for k, v in data["equity"].items()}
        out = args.out or Path(args.json_path).parent
        paths = write_reports(data, out)
        print("wrote", {k: str(v) for k, v in paths.items()})
        return

    out = args.out or (root / "packages" / "simulator" / "results")
    kwargs = {"seed": args.seed, "days": args.days}
    fund = None
    if args.forecast == "ml":
        if args.scenario not in {"historical", "energy_charts"}:
            p.error("--forecast ml needs --scenario historical (TSO day-ahead fundamentals come from the Energy-Charts cache)")
        from gridpilot_forecast.gate_forecast import fundamentals_from_cache, lag_fundamentals
        fund = fundamentals_from_cache(args.cache or (root / "packages" / "forecast" / "data" / "cache" / "de_lu_hourly.csv.gz"))
        fund = lag_fundamentals(fund, args.fundamentals_vintage)
    if args.scenario in {"historical", "energy_charts"}:
        cache = args.cache or (root / "packages" / "forecast" / "data" / "cache" / "de_lu_hourly.csv.gz")
        kwargs = {"cache": cache}
        # load_scenario historical doesn't take seed/days the same way
        win = {k: v for k, v in (("start", args.start), ("end", args.end)) if v}
        if args.warmup_days:
            win["warmup_days"] = args.warmup_days
        scen = load_scenario("historical", cache=cache, **win)
    else:
        scen = load_scenario(args.scenario, seed=args.seed, days=args.days)
    cfg = SimConfig(speed=args.speed, seed=args.seed, policy=args.policy, cvar_lambda=args.cvar_lambda, cvar_scenarios=args.cvar_scenarios,
                    efc_budget=args.efc_budget, efc_lambda_max=args.efc_lambda_max,
                    warranty_units_per_year=args.warranty_units, warranty_daily_max=args.warranty_daily_max,
                    warranty_basis=args.warranty_basis, warranty_reset=args.warranty_reset,
                    forecast=args.forecast, project_soc=not args.gate_soc,
                    info_set=args.info_set or ("published" if args.forecast == "ml" else "strict"),
                    fundamentals=fund, fan_calibration=args.fan_calibration,
                    fan_calibration_lr=args.fan_calibration_lr,
                    anchored_shade=args.anchored_shade if args.anchored_shade == "learned" else float(args.anchored_shade),
                    spread_margin_mult=args.spread_margin,
                    xlinks_candidates=args.xlinks_candidates,  # str -> resolve_candidates in SimConfig (v0.22.0)
                    price_impact_eur_mwh_per_mw=args.price_impact,
                    impact_aware_planning=args.impact_aware_planning,
                    xlinks_dropped_child_aware=args.xlinks_dropped_child_aware,
                    xlinks_scenario_drop_threshold=args.xlinks_scenario_drop_threshold,
                    forecast_correction=args.forecast_correction,
                    forecast_correction_days=args.forecast_correction_days,
                    forecast_correction_min_days=min(10, args.forecast_correction_days),
                    forecast_correction_weight=args.forecast_correction_weight)
    if scen.name == "forecast_failure":
        cfg.forecast_bias = 80.0
    print(
        f"gridpilot-sim run scenario={scen.name} kind={scen.kind} ticks={len(scen.prices)} "
        f"speed={cfg.speed} seed={cfg.seed} policy={cfg.policy} efc_budget={cfg.efc_budget} (paper only)",
        flush=True,
    )
    summary = run_simulation(scen, cfg)
    paths = write_reports(summary, out)
    pnl = summary["pnl"]
    print(
        f"ML net {pnl['ml_net_eur']:.2f} €  |  threshold net {pnl['threshold_net_eur']:.2f} €  |  "
        f"PF oracle net {pnl['perfect_foresight_net_eur']:.2f} €  "
        f"(paper only, not real-money)",
        flush=True,
    )
    print("wrote", {k: str(v) for k, v in paths.items()}, flush=True)


def _launch_dashboard(root: Path) -> None:
    app = root / "packages" / "simulator" / "src" / "gridpilot_simulator" / "dashboard.py"
    try:
        from streamlit.web import cli as stcli
    except Exception as exc:  # pragma: no cover
        raise SystemExit("Streamlit is required: pip install -e '.[ui]'") from exc
    sys.argv = ["streamlit", "run", str(app), "--server.headless=true"]
    stcli.main()


if __name__ == "__main__":
    main()

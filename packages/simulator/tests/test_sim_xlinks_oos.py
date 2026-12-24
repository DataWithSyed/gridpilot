"""v0.24.0: previous-year out-of-sample re-test of the Exclusive Links candidate menu (paper only)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _res():
    return json.loads((BENCH / "xlinks_oos_sim.json").read_text())


def test_windows_do_not_overlap_and_script_is_paper_only():
    sys.path.insert(0, str(SCRIPTS))
    import run_xlinks_oos_sim as m

    assert pd.Timestamp(m.OOS_END) < pd.Timestamp("2025-11-01")
    assert "Paper trading only" in (SCRIPTS / "run_xlinks_oos_sim.py").read_text()
    assert m.PRE_DECLARED["primary"] == "N=0: ext13 minus all6"


def test_result_flags_and_slope_sample_precede_window():
    r = _res()
    assert r["paper_trading_only"] is True and r["no_real_orders"] is True
    assert r["window"][0] == "2024-11-01" and r["reference_window"][0] == "2025-11-01"
    assert "before the previous-year window" in r["slope_proxy_linear"]["sample"]
    assert "CC BY 4.0" in r["attribution"]


def test_daily_csv_reproduces_primary_contrast():
    d = pd.read_csv(BENCH / "xlinks_oos_sim_daily_net.csv", index_col=0, parse_dates=True)
    assert len(d) == 364
    r = _res()
    q = d["ext13|N=0"] - d["all6|N=0"]
    p = r["daily_net_ci"]["0"]["PRIMARY_ext13_minus_all6"]
    assert abs(q.mean() - p["mean_diff"]) < 1e-3  # csv written with 2 decimals
    assert p["ci_low"] > 0  # the gain repeats out of sample, smaller than v0.22.0
    assert p["mean_diff"] < r["reference_daily_net_ci"]["0"]["PRIMARY_ext13_minus_all6"]["mean_diff"]
    losing = q[q < -1e-6]
    assert list(losing.index.strftime("%Y-%m-%d")) == ["2025-05-10"]
    q1 = d["ext13|N=1000"] - d["all6|N=1000"]
    assert (q1 >= -1e-6).all()

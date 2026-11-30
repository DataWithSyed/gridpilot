"""v0.13.0: fundamentals vintages for the ML gate-closure path (paper only)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gridpilot_forecast.gate_forecast import RES_KEYS, lag_fundamentals


def _panels(days: int = 5) -> dict[str, pd.DataFrame]:
    idx = pd.date_range("2026-03-27", periods=days, freq="D")
    base = {k: pd.DataFrame(np.arange(days)[:, None] * 100.0 + np.arange(24)[None, :] + off, index=idx, columns=range(24))
            for k, off in (("price", 0.0), ("load_fc", 50_000.0), ("solar_fc", 1_000.0),
                           ("wind_onshore_fc", 2_000.0), ("wind_offshore_fc", 3_000.0))}
    base["wind_fc"] = base["wind_onshore_fc"] + base["wind_offshore_fc"]
    base["residual_load_fc"] = base["load_fc"] - base["solar_fc"] - base["wind_fc"]
    return base


def test_latest_is_identity_and_none_drops_fundamentals():
    p = _panels()
    out = lag_fundamentals(p, "latest")
    for k in p:
        pd.testing.assert_frame_equal(out[k], p[k])
    assert lag_fundamentals(p, "none") is None
    with pytest.raises(ValueError):
        lag_fundamentals(p, "lag2")


def test_lag1_res_shifts_wind_solar_only_and_rebuilds_residual_load():
    p = _panels()
    out = lag_fundamentals(p, "lag1-res")
    d0, d1 = p["solar_fc"].index[0], p["solar_fc"].index[1]
    for k in RES_KEYS:
        assert out[k].loc[d0].isna().all()                       # no D-1 forecast for the first day
        np.testing.assert_allclose(out[k].loc[d1].to_numpy(), p[k].loc[d0].to_numpy())
    pd.testing.assert_frame_equal(out["load_fc"], p["load_fc"])
    pd.testing.assert_frame_equal(out["price"], p["price"])
    rl = out["load_fc"] - out["solar_fc"] - out["wind_onshore_fc"] - out["wind_offshore_fc"]
    pd.testing.assert_frame_equal(out["residual_load_fc"], rl)
    assert p["solar_fc"].loc[d1].iloc[0] != out["solar_fc"].loc[d1].iloc[0]   # input not mutated


def test_lag1_all_also_shifts_load_and_gaps_are_not_filled():
    p = _panels()
    p = {k: v.drop(v.index[2]) for k, v in p.items()}           # missing calendar day
    out = lag_fundamentals(p, "lag1-all")
    d3 = p["load_fc"].index[2]                                    # the day after the gap
    assert out["load_fc"].loc[d3].isna().all()                    # D-1 missing -> D missing, no ffill
    d4 = p["load_fc"].index[3]
    np.testing.assert_allclose(out["load_fc"].loc[d4].to_numpy(), p["load_fc"].loc[d3].to_numpy())


def test_cli_accepts_vintage_flag():
    from gridpilot_simulator import cli
    import inspect
    assert "--fundamentals-vintage" in inspect.getsource(cli)

"""v0.23.0: causal candidate pruning wired into SimConfig and the engine (paper only)."""
from __future__ import annotations

import pytest

from gridpilot_simulator.engine import SimConfig, run_simulation
from gridpilot_simulator.scenarios import load_scenario


def test_simconfig_validates_prune_fields():
    cfg = SimConfig(policy="exclusive_links", xlinks_candidates="ext13", xlinks_prune_top_m=6)
    assert cfg.xlinks_prune_top_m == 6 and cfg.xlinks_prune_dup_value == "inherit"
    with pytest.raises(ValueError):
        SimConfig(policy="exclusive_links", xlinks_prune_top_m=-1)
    with pytest.raises(ValueError):
        SimConfig(policy="exclusive_links", xlinks_prune_dup_value="nope")


def test_engine_prunes_family_to_top_m_causally():
    scen = load_scenario("normal", seed=3)
    cfg = SimConfig(policy="exclusive_links", xlinks_candidates="ext13", xlinks_prune_top_m=3,
                    xlinks_prune_window=5, xlinks_prune_min_days=2)
    s = run_simulation(scen, cfg)
    xl = s["exclusive_links"]
    plog = xl["prune"]["log"]
    assert plog and all(len(e["selected"]) == 3 and e["selected"][0] == "lock" for e in plog)
    # causal: number of scored days never exceeds the selections already made before it
    assert all(e["n_history"] < i + 1 for i, e in enumerate(plog))
    assert all(e.get("n_alternatives", 0) <= 3 for e in xl["log"])

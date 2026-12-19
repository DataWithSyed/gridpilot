"""v0.22.0: Exclusive Links candidate presets wired into SimConfig (paper only)."""
from __future__ import annotations

import pytest

from gridpilot_forecast.exclusive_links import resolve_candidates
from gridpilot_simulator.engine import SimConfig


def test_simconfig_resolves_preset_strings():
    cfg = SimConfig(policy="exclusive_links", xlinks_candidates="ext13")
    assert cfg.xlinks_candidates == resolve_candidates("ext13") and len(cfg.xlinks_candidates) == 13
    assert SimConfig(policy="exclusive_links", xlinks_candidates="lock,vol_hi").xlinks_candidates == ("lock", "vol_hi")


def test_simconfig_rejects_unknown_candidate():
    with pytest.raises(ValueError):
        SimConfig(policy="exclusive_links", xlinks_candidates="all6,nope")

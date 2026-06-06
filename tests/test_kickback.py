"""Tests for input kickback impulses."""

from __future__ import annotations

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode
from comparator_model.kickback import simulate_kickback


def test_kickback_sign() -> None:
    """Kickback pulls vip down and vin up on a decision toggle."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    imp = ComparatorImpairmentConfig(
        kickback_coulombs=1e-15,
        cin_p_f=100e-15,
        cin_n_f=100e-15,
    )
    result = simulate_kickback(cfg, imp)
    assert result["prev_decision"] != result["decision"]
    assert result["delta_vip_v"] < 0.0
    assert result["delta_vin_v"] > 0.0

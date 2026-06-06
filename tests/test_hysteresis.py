"""Tests for hysteresis sweeps and width measurement."""

from __future__ import annotations

import pytest

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode
from comparator_model.static import simulate_hysteresis_sweep


def test_hysteresis_width_measurement() -> None:
    """Measured hysteresis width matches configured hysteresis_v."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    hysteresis_v = 8e-3
    imp = ComparatorImpairmentConfig(hysteresis_v=hysteresis_v)
    sweep = simulate_hysteresis_sweep(cfg, imp)
    assert sweep["hysteresis_measured_v"] == pytest.approx(hysteresis_v, abs=2e-3)
    assert abs(sweep["v_trip_up_v"] - sweep["v_trip_dn_v"]) == pytest.approx(
        hysteresis_v, abs=2e-3
    )

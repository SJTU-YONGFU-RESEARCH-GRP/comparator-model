"""Tests for trip-point sweeps and metrics."""

from __future__ import annotations

import pytest

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode
from comparator_model.static import compute_trip_metrics, simulate_trip_sweep


def test_ideal_trip_at_vref() -> None:
    """Ideal comparator trips at the reference voltage."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    imp = ComparatorImpairmentConfig()
    trip = simulate_trip_sweep(cfg, imp)
    metrics = compute_trip_metrics(trip, cfg)
    assert metrics.v_trip_v == pytest.approx(cfg.vref_v, abs=1e-3)
    assert metrics.offset_error_v == pytest.approx(0.0, abs=1e-3)


def test_offset_v_shifts_trip_by_offset() -> None:
    """Static offset shifts measured trip voltage by offset_v."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    offset_v = 3e-3
    imp = ComparatorImpairmentConfig(offset_v=offset_v)
    trip = simulate_trip_sweep(cfg, imp)
    metrics = compute_trip_metrics(trip, cfg)
    assert metrics.v_trip_v == pytest.approx(cfg.vref_v + offset_v, abs=1e-3)
    assert metrics.offset_error_v == pytest.approx(offset_v, abs=1e-3)

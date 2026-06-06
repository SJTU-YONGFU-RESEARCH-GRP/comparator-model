"""Tests for flash comparator array use case."""

from __future__ import annotations

from dataclasses import replace

import pytest

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode, UseCase
from comparator_model.model import flash_decision
from comparator_model.static import compute_trip_metrics, simulate_trip_sweep


def test_flash_threshold_offsets_v_per_index() -> None:
    """Per-index threshold_offsets_v shifts each comparator trip point."""
    offsets = (0.0, 5e-3, -3e-3)
    imp = ComparatorImpairmentConfig(threshold_offsets_v=offsets)
    base = ComparatorConfig(
        vref_v=0.5,
        bits=4,
        use_case=UseCase.FLASH,
        mode=ComparatorMode.CONTINUOUS,
    )

    trips: list[float] = []
    for index in (0, 1, 2):
        cfg = replace(base, flash_index=index)
        waveform = simulate_trip_sweep(cfg, imp)
        metrics = compute_trip_metrics(waveform, cfg)
        trips.append(metrics.v_trip_v)

    assert trips[0] == pytest.approx(base.effective_vref_v(0), abs=1e-3)
    assert trips[1] == pytest.approx(base.effective_vref_v(1) + offsets[1], abs=1e-3)
    assert trips[2] == pytest.approx(base.effective_vref_v(2) + offsets[2], abs=1e-3)

    above = flash_decision(base.effective_vref_v(1) + offsets[1] + 1e-6, base, imp, 1)
    below = flash_decision(base.effective_vref_v(1) + offsets[1] - 1e-6, base, imp, 1)
    assert above.decision == 1
    assert below.decision == -1

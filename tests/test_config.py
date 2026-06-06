"""Tests for configuration dataclasses."""

from __future__ import annotations

import pytest

from comparator_model.config import (
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
    PortStyle,
    UseCase,
)


def test_comparator_config_defaults() -> None:
    """ComparatorConfig uses documented default values."""
    cfg = ComparatorConfig()
    assert cfg.mode == ComparatorMode.CLOCKED
    assert cfg.port_style == PortStyle.SINGLE_ENDED
    assert cfg.use_case == UseCase.GENERIC
    assert cfg.vref_v == 0.5
    assert cfg.voh_v == 1.0
    assert cfg.vol_v == 0.0
    assert cfg.fs_hz == 1e6
    assert cfg.bits == 10


def test_impairment_enabled_false_when_ideal() -> None:
    """ComparatorImpairmentConfig.enabled is False for default impairments."""
    imp = ComparatorImpairmentConfig()
    assert imp.enabled is False


def test_impairment_enabled_true_with_offset() -> None:
    """ComparatorImpairmentConfig.enabled is True when offset is non-zero."""
    imp = ComparatorImpairmentConfig(offset_v=2e-3)
    assert imp.enabled is True


def test_lsb_v_for_flash() -> None:
    """lsb_v derives from flash resolution bits."""
    cfg = ComparatorConfig(bits=10, use_case=UseCase.FLASH)
    assert cfg.lsb_v == pytest.approx(1.0 / (1 << 10))
    assert cfg.max_code == 1023


def test_threshold_offsets_v_per_index() -> None:
    """threshold_offsets_v supplies per-comparator offsets in volts."""
    imp = ComparatorImpairmentConfig(threshold_offsets_v=(0.0, 5e-3, -3e-3))
    assert imp.threshold_offset_at(0) == 0.0
    assert imp.threshold_offset_at(1) == 5e-3
    assert imp.threshold_offset_at(2) == -3e-3

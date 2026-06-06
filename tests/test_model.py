"""Tests for core comparator model functions."""

from __future__ import annotations

import pytest

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode, PortStyle
from comparator_model.model import (
    ComparatorState,
    comparator_step,
    compute_propagation_delay,
    effective_differential,
    propagation_delay_s,
)


def test_effective_differential_single_ended() -> None:
    """Single-ended mode compares vip against effective reference."""
    cfg = ComparatorConfig(vref_v=0.5, port_style=PortStyle.SINGLE_ENDED)
    imp = ComparatorImpairmentConfig()
    v_diff = effective_differential(0.6, 0.5, cfg, imp)
    assert v_diff == pytest.approx(0.1)


def test_effective_differential_differential() -> None:
    """Differential mode uses vip minus vin."""
    cfg = ComparatorConfig(port_style=PortStyle.DIFFERENTIAL)
    imp = ComparatorImpairmentConfig()
    v_diff = effective_differential(0.7, 0.5, cfg, imp)
    assert v_diff == pytest.approx(0.2)


def test_decision_sign_positive_and_negative() -> None:
    """comparator_step returns high output for positive differential."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    imp = ComparatorImpairmentConfig()
    high_state, high = comparator_step(
        0.6,
        0.5,
        cfg,
        imp,
        ComparatorState(prev_decision=-1, prev_v_out=cfg.vol_v),
        clk_rising=True,
    )
    low_state, low = comparator_step(
        0.4,
        0.5,
        cfg,
        imp,
        ComparatorState(prev_decision=-1, prev_v_out=cfg.vol_v),
        clk_rising=True,
    )
    assert high.decision == 1
    assert high.v_out == cfg.voh_v
    assert low.decision == -1
    assert low.v_out == cfg.vol_v
    assert high_state.prev_v_out == cfg.voh_v
    assert low_state.prev_v_out == cfg.vol_v


def test_t_pd_increases_with_c_load_f() -> None:
    """Propagation delay grows with output load capacitance."""
    imp_light = ComparatorImpairmentConfig(c_load_f=100e-15)
    imp_heavy = ComparatorImpairmentConfig(c_load_f=1e-12)
    t_light = propagation_delay_s(10e-3, imp_light)
    t_heavy = propagation_delay_s(10e-3, imp_heavy)
    assert t_heavy > t_light


def test_t_pd_decreases_with_overdrive() -> None:
    """Propagation delay shrinks as overdrive increases."""
    imp = ComparatorImpairmentConfig()
    t_small_od = compute_propagation_delay(1e-3, imp)
    t_large_od = compute_propagation_delay(50e-3, imp)
    assert t_large_od < t_small_od

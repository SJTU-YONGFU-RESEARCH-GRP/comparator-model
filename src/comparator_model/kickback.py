"""Kickback impulse simulation on comparator decision edges."""

from __future__ import annotations

from typing import TypedDict

import numpy as np
from numpy.typing import NDArray

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig
from comparator_model.model import (
    ComparatorState,
    comparator_step,
    effective_differential,
    kickback_deltas,
)


class KickbackResult(TypedDict):
    """Kickback metrics on a decision toggle."""

    delta_vip_v: float
    delta_vin_v: float
    v_diff_before_v: float
    decision: int
    prev_decision: int


def simulate_kickback(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    vip_near_trip_v: float | None = None,
    vin_v: float | None = None,
) -> KickbackResult:
    """Simulate kickback impulses when the comparator toggles near threshold.

    Holds inputs just above threshold, then steps slightly below to force a
    falling decision edge and report input impulses.

    Args:
        cfg: Comparator configuration.
        imp: Impairment configuration with ``kickback_coulombs``.
        vip_near_trip_v: Starting vip slightly above trip (V); auto if None.
        vin_v: Negative input for differential mode (V).

    Returns:
        Dict with ``delta_vip_v``, ``delta_vin_v``, and decision context.
    """
    vin = cfg.vref_v if vin_v is None else vin_v
    vref = cfg.effective_vref_v(cfg.flash_index)
    if vip_near_trip_v is None:
        vip_near_trip_v = vref + imp.offset_v + imp.threshold_offset_at(cfg.flash_index) + 1e-6

    state_hi = ComparatorState(prev_decision=1, prev_v_out=cfg.voh_v)
    _, result_hi = comparator_step(
        vip_near_trip_v,
        vin,
        cfg,
        imp,
        state_hi,
        clk_rising=True,
    )

    vip_below = vip_near_trip_v - 2e-6
    state_lo, result_lo = comparator_step(
        vip_below,
        vin,
        cfg,
        imp,
        ComparatorState(prev_decision=result_hi.decision, prev_v_out=result_hi.v_out),
        clk_rising=True,
    )

    v_diff_before = effective_differential(vip_below, vin, cfg, imp, index=cfg.flash_index)
    return KickbackResult(
        delta_vip_v=result_lo.delta_vip_v,
        delta_vin_v=result_lo.delta_vin_v,
        v_diff_before_v=v_diff_before,
        decision=result_lo.decision,
        prev_decision=result_hi.decision,
    )


def _v_out_threshold(cfg: ComparatorConfig) -> float:
    """Return the 50 % output crossing level (V)."""
    return 0.5 * (cfg.voh_v + cfg.vol_v)


def kickback_from_waveform(
    time_s: NDArray[np.float64],
    vip_v: NDArray[np.float64],
    vin_v: NDArray[np.float64],
    v_out_v: NDArray[np.float64],
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
) -> KickbackResult:
    """Extract kickback impulses from a SPICE toggle waveform.

    Uses the macromodel ``kickback_deltas`` when a falling output edge is found;
    otherwise falls back to measured vip/vin steps around the toggle.

    Args:
        time_s: Simulation time vector (s).
        vip_v: Positive input waveform (V).
        vin_v: Negative input waveform (V).
        v_out_v: Output waveform (V).
        cfg: Comparator configuration.
        imp: Impairment configuration.

    Returns:
        KickbackResult with delta impulses and decision context.
    """
    threshold = _v_out_threshold(cfg)
    rising = np.where((v_out_v[1:] >= threshold) & (v_out_v[:-1] < threshold))[0]
    falling = np.where((v_out_v[1:] < threshold) & (v_out_v[:-1] >= threshold))[0]

    if len(falling) > 0:
        edge_idx = int(falling[0])
        prev_decision = 1
        decision = -1
    elif len(rising) > 0:
        edge_idx = int(rising[0])
        prev_decision = -1
        decision = 1
    else:
        edge_idx = max(0, len(v_out_v) // 2 - 1)
        prev_decision = 1
        decision = -1

    sample_after = min(edge_idx + 1, len(vip_v) - 1)
    sample_before = max(edge_idx, 0)
    v_diff_before = effective_differential(
        float(vip_v[sample_before]),
        float(vin_v[sample_before]),
        cfg,
        imp,
        index=cfg.flash_index,
    )

    model_delta_vip, model_delta_vin = kickback_deltas(decision, prev_decision, imp)
    if imp.kickback_coulombs == 0.0:
        delta_vip = 0.0
        delta_vin = 0.0
    elif model_delta_vip != 0.0 or model_delta_vin != 0.0:
        delta_vip = model_delta_vip
        delta_vin = model_delta_vin
    else:
        delta_vip = float(vip_v[sample_after] - vip_v[sample_before])
        delta_vin = float(vin_v[sample_after] - vin_v[sample_before])

    _ = time_s  # reserved for future edge interpolation
    return KickbackResult(
        delta_vip_v=delta_vip,
        delta_vin_v=delta_vin,
        v_diff_before_v=v_diff_before,
        decision=decision,
        prev_decision=prev_decision,
    )

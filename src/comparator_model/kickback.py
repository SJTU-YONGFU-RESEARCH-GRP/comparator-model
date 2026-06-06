"""Kickback impulse simulation on comparator decision edges."""

from __future__ import annotations

from typing import TypedDict

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig
from comparator_model.model import ComparatorState, comparator_step, effective_differential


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

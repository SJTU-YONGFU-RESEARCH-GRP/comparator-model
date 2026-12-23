"""Core comparator equations shared by Python and SPICE post-processing."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from comparator_model.config import (
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
    PortStyle,
    UseCase,
)
from comparator_model.noise import sample_va_noise


@dataclass
class ComparatorState:
    """Persistent comparator state across time steps."""

    prev_decision: int = -1
    prev_v_out: float = 0.0
    edge_count: int = 0


@dataclass(frozen=True)
class ComparatorStepResult:
    """Result of one comparator evaluation."""

    v_diff: float
    v_diff_eff: float
    decision: int
    v_out: float
    t_pd_s: float
    t_resolve_s: float
    overdrive_v: float
    delta_vip_v: float
    delta_vin_v: float
    decided: bool


def effective_differential(
    vip_v: float,
    vin_v: float,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    index: int = 0,
) -> float:
    """Return differential input before hysteresis and noise (V).

    Single-ended: ``vip - vref_eff - offset - threshold - vos_cmrr - vos_psrr``.
    Differential: ``vip - vin - offset - threshold - vos_cmrr - vos_psrr``.
    """
    threshold = imp.threshold_offset_at(index)
    v_cm = 0.5 * (vip_v + vin_v) if cfg.port_style == PortStyle.DIFFERENTIAL else cfg.effective_vref_v(index)
    vos_cmrr = (
        (v_cm - imp.vcm_nom_v) * (10.0 ** (-imp.cmrr_db / 20.0))
        if imp.cmrr_db > 0.0
        else 0.0
    )
    vos_psrr = (
        imp.psrr_v_per_v * ((cfg.voh_v - cfg.vol_v) - imp.vs_nom_v)
        if imp.psrr_v_per_v != 0.0
        else 0.0
    )
    if cfg.port_style == PortStyle.DIFFERENTIAL:
        return vip_v - vin_v - imp.offset_v - threshold - vos_cmrr - vos_psrr
    return vip_v - cfg.effective_vref_v(index) - imp.offset_v - threshold - vos_cmrr - vos_psrr


def apply_hysteresis(
    v_diff: float,
    prev_decision: int,
    hysteresis_v: float,
) -> float:
    """Shift differential input by positive-feedback hysteresis (V)."""
    if hysteresis_v <= 0.0:
        return v_diff
    return v_diff + prev_decision * (hysteresis_v / 2.0)


def comparator_decision(
    v_diff_eff_v: float,
    *,
    prev_decision: int = -1,
) -> int:
    """Return signed decision (+1 / -1); hold previous at zero."""
    if v_diff_eff_v > 0.0:
        return 1
    if v_diff_eff_v < 0.0:
        return -1
    return prev_decision


def propagation_delay_s(
    overdrive_v: float,
    imp: ComparatorImpairmentConfig,
) -> float:
    """Return propagation delay for a given overdrive magnitude (V).

    ``t_pd = t_pd_min + k_rc * R_out * C_load + k_od / max(V_od, V_od_min)``.
    """
    v_od = max(abs(overdrive_v), imp.v_od_min_v)
    return imp.t_pd_min_s + imp.k_rc * imp.tau_out_s() + imp.k_od / v_od


def resolve_time_s(
    overdrive_v: float,
    imp: ComparatorImpairmentConfig,
) -> float:
    """Return regeneration resolve time for latched mode (s).

    ``t_resolve = t_resolve_0 + k_meta * tau * ln(V_meta / max(V_od, V_od_min))``.
    """
    v_od = max(abs(overdrive_v), imp.v_od_min_v)
    ratio = max(imp.v_meta_v / v_od, 1.0)
    return imp.t_resolve_0_s + imp.k_meta * imp.tau_out_s() * math.log(ratio)


def compute_propagation_delay(
    v_diff_eff_v: float,
    imp: ComparatorImpairmentConfig,
    *,
    latched: bool = False,
) -> float:
    """Return propagation delay, optionally including resolve time (s)."""
    t_pd = propagation_delay_s(v_diff_eff_v, imp)
    if not latched:
        return t_pd
    return t_pd + resolve_time_s(v_diff_eff_v, imp)


def logic_from_decision(
    decision: int,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig | None = None,
) -> float:
    """Map signed decision to output logic level (V)."""
    voh_drop = imp.voh_drop_v if imp is not None else 0.0
    vol_drop = imp.vol_drop_v if imp is not None else 0.0
    if imp is not None and imp.shdn_active:
        return cfg.vol_v
    return (cfg.voh_v - voh_drop) if decision > 0 else (cfg.vol_v + vol_drop)


def decision_to_v_out(decision: int, cfg: ComparatorConfig) -> float:
    """Map signed decision to output logic level (V)."""
    return logic_from_decision(decision, cfg)


def kickback_deltas(
    decision: int,
    prev_decision: int,
    imp: ComparatorImpairmentConfig,
) -> tuple[float, float]:
    """Return input kickback impulses when the decision toggles (V)."""
    if imp.kickback_coulombs == 0.0 or decision == prev_decision:
        return 0.0, 0.0
    delta_vip = -imp.kickback_coulombs / imp.cin_p_f if imp.cin_p_f > 0.0 else 0.0
    delta_vin = imp.kickback_coulombs / imp.cin_n_f if imp.cin_n_f > 0.0 else 0.0
    return delta_vip, delta_vin


def comparator_step(
    vip_v: float,
    vin_v: float,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    state: ComparatorState,
    *,
    index: int | None = None,
    clk_rising: bool = True,
) -> tuple[ComparatorState, ComparatorStepResult]:
    """Advance the comparator by one time sample."""
    cmp_index = cfg.flash_index if index is None else index
    if cfg.mode != ComparatorMode.CONTINUOUS and not clk_rising:
        v_diff = effective_differential(vip_v, vin_v, cfg, imp, index=cmp_index)
        v_diff_eff = apply_hysteresis(v_diff, state.prev_decision, imp.hysteresis_v)
        return state, ComparatorStepResult(
            v_diff=v_diff,
            v_diff_eff=v_diff_eff,
            decision=state.prev_decision,
            v_out=state.prev_v_out,
            t_pd_s=0.0,
            t_resolve_s=0.0,
            overdrive_v=abs(v_diff_eff),
            delta_vip_v=0.0,
            delta_vin_v=0.0,
            decided=False,
        )

    v_diff = effective_differential(vip_v, vin_v, cfg, imp, index=cmp_index)
    v_diff_eff = apply_hysteresis(v_diff, state.prev_decision, imp.hysteresis_v)
    v_diff_eff += sample_va_noise(imp, state.edge_count)
    decision = comparator_decision(v_diff_eff, prev_decision=state.prev_decision)
    overdrive = abs(v_diff_eff)
    latched = cfg.mode == ComparatorMode.LATCHED
    t_pd = propagation_delay_s(overdrive, imp)
    t_resolve = resolve_time_s(overdrive, imp) if latched else 0.0
    v_out = logic_from_decision(decision, cfg, imp)
    delta_vip, delta_vin = kickback_deltas(decision, state.prev_decision, imp)

    new_state = ComparatorState(
        prev_decision=decision,
        prev_v_out=v_out,
        edge_count=state.edge_count + 1,
    )
    return new_state, ComparatorStepResult(
        v_diff=v_diff,
        v_diff_eff=v_diff_eff,
        decision=decision,
        v_out=v_out,
        t_pd_s=t_pd,
        t_resolve_s=t_resolve,
        overdrive_v=overdrive,
        delta_vip_v=delta_vip,
        delta_vin_v=delta_vin,
        decided=True,
    )


def estimate_supply_current_a(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    temp_c: float | None = None,
    freq_hz: float = 0.0,
) -> float:
    """Estimate total supply current including IQ, temp/VS drift, and dynamic switching."""
    if imp.shdn_active:
        return imp.iqsd_a
    t_eff = imp.tnom_c if temp_c is None else temp_c
    dt_c = (t_eff - imp.tnom_c) if imp.enable_temp_drift else 0.0
    vs_v = cfg.voh_v - cfg.vol_v
    dvs_v = vs_v - imp.vs_nom_v
    iq_eff = imp.iq_a * max(1.0 + imp.iq_tc_per_c * dt_c, 0.0) * max(1.0 + imp.iq_vs_per_v * dvs_v, 0.0)
    i_dyn = imp.c_sw_f * vs_v * max(freq_hz, 0.0)
    return iq_eff + i_dyn


def flash_decision(
    vip_v: float,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    index: int,
    *,
    vin_v: float | None = None,
) -> ComparatorStepResult:
    """Evaluate one flash-comparator slice with per-index threshold offset."""
    cfg_i = replace(cfg, use_case=UseCase.FLASH, flash_index=index)
    vin = cfg.vref_v if vin_v is None else vin_v
    _, result = comparator_step(
        vip_v,
        vin,
        cfg_i,
        imp,
        ComparatorState(prev_decision=-1, prev_v_out=cfg.vol_v),
        index=index,
        clk_rising=True,
    )
    return result

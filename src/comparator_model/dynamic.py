"""Dynamic delay and output-load characterization."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from numpy.typing import NDArray

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode
from comparator_model.io import clock_pulse_waveform, rising_edge_indices
from comparator_model.model import (
    ComparatorState,
    comparator_step,
    decision_to_v_out,
    propagation_delay_s,
)


class DelayWaveform(TypedDict):
    """Delay bench waveform bundle."""

    time_s: NDArray[np.float64]
    vip_v: NDArray[np.float64]
    v_out_v: NDArray[np.float64]
    clk: NDArray[np.float64]
    t_pd_measured_s: float
    t_pd_model_s: float


@dataclass(frozen=True)
class CloadDelayRow:
    """One row of delay-vs-C_load sweep."""

    c_load_f: float
    t_pd_model_s: float
    tau_out_s: float


@dataclass(frozen=True)
class CloadDelayTable:
    """Delay metrics versus programmable output load."""

    rows: tuple[CloadDelayRow, ...]
    overdrive_v: float


def _apply_simple_style(ax: plt.Axes) -> None:
    """Apply minimal matplotlib axis styling."""
    ax.grid(alpha=0.35)
    ax.tick_params(axis="both", labelsize=10)


def _simulate_delay_waveform(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    overdrive_v: float,
    num_periods: int,
    samples_per_period: int = 1024,
) -> DelayWaveform:
    """Run a clocked step response and measure output delay."""
    period_s = 1.0 / cfg.fs_hz
    num_samples = max(num_periods * samples_per_period, samples_per_period * 2)
    dt = period_s / samples_per_period
    time_s = np.arange(num_samples, dtype=np.float64) * dt
    clk = clock_pulse_waveform(time_s, cfg.fs_hz)

    vref = cfg.effective_vref_v(cfg.flash_index)
    vip = np.full(num_samples, vref, dtype=np.float64)
    step_idx = samples_per_period
    vip[step_idx:] = vref + overdrive_v

    vin = np.full(num_samples, cfg.vref_v, dtype=np.float64)
    v_out = np.full(num_samples, cfg.vol_v, dtype=np.float64)
    state = ComparatorState(prev_decision=-1, prev_v_out=cfg.vol_v)
    edges = rising_edge_indices(clk)
    edge_after_step = edges[edges >= step_idx]
    if len(edge_after_step) == 0:
        edge_after_step = edges[-1:] if len(edges) > 0 else np.array([step_idx], dtype=np.int64)

    sample_edge = int(edge_after_step[0])
    t_pd_model = 0.0
    t_cross = float("nan")
    v_threshold = 0.5 * (cfg.voh_v + cfg.vol_v)

    pending_v_out: float | None = None
    pending_time = 0.0

    for idx in range(num_samples):
        clk_rising = idx in set(edges)
        if cfg.mode == ComparatorMode.CONTINUOUS:
            clk_rising = idx >= step_idx

        state, result = comparator_step(
            float(vip[idx]),
            float(vin[idx]),
            cfg,
            imp,
            state,
            clk_rising=clk_rising,
        )

        if result.decided and idx == sample_edge:
            t_pd_model = result.t_pd_s
            pending_v_out = decision_to_v_out(result.decision, cfg)
            pending_time = time_s[idx] + t_pd_model

        if pending_v_out is not None and time_s[idx] >= pending_time:
            state = ComparatorState(
                prev_decision=result.decision,
                prev_v_out=pending_v_out,
                edge_count=state.edge_count,
            )
            if np.isnan(t_cross):
                t_cross = float(time_s[idx])

        v_out[idx] = state.prev_v_out

    t_pd_measured = t_cross - time_s[sample_edge] if not np.isnan(t_cross) else t_pd_model
    t_pd_nominal = propagation_delay_s(overdrive_v, imp)

    return DelayWaveform(
        time_s=time_s,
        vip_v=vip,
        v_out_v=v_out,
        clk=clk,
        t_pd_measured_s=float(t_pd_measured),
        t_pd_model_s=float(t_pd_nominal),
    )


def simulate_delay(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    overdrive_v: float = 10e-3,
    num_periods: int = 5,
) -> DelayWaveform:
    """Simulate propagation delay after an input step with overdrive.

    Args:
        cfg: Comparator configuration.
        imp: Impairment configuration including ``c_load_f``.
        overdrive_v: Step magnitude above reference (V).
        num_periods: Number of clock periods in the capture.

    Returns:
        Waveform dict with measured and model ``t_pd`` (s).
    """
    return _simulate_delay_waveform(
        cfg,
        imp,
        overdrive_v=overdrive_v,
        num_periods=num_periods,
    )


def simulate_delay_vs_cload(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    c_load_values: list[float],
    overdrive_v: float,
) -> CloadDelayTable:
    """Sweep programmable ``c_load_f`` and tabulate model propagation delay.

    Args:
        cfg: Comparator configuration.
        imp: Base impairment config; ``c_load_f`` is overridden per row.
        overdrive_v: Input overdrive for delay evaluation (V).

    Returns:
        Table of ``t_pd`` versus ``c_load_f``.
    """
    rows: list[CloadDelayRow] = []
    for c_load in c_load_values:
        imp_row = ComparatorImpairmentConfig(
            offset_v=imp.offset_v,
            hysteresis_v=imp.hysteresis_v,
            sigma_noise_v=imp.sigma_noise_v,
            r_out_ohm=imp.r_out_ohm,
            c_load_f=c_load,
            t_pd_min_s=imp.t_pd_min_s,
            k_rc=imp.k_rc,
            k_od=imp.k_od,
            v_od_min_v=imp.v_od_min_v,
            t_resolve_0_s=imp.t_resolve_0_s,
            k_meta=imp.k_meta,
            v_meta_v=imp.v_meta_v,
            kickback_coulombs=imp.kickback_coulombs,
            cin_p_f=imp.cin_p_f,
            cin_n_f=imp.cin_n_f,
            threshold_offset_v=imp.threshold_offset_v,
            threshold_offsets_v=imp.threshold_offsets_v,
            noise_seed=imp.noise_seed,
        )
        t_pd = propagation_delay_s(overdrive_v, imp_row)
        rows.append(
            CloadDelayRow(
                c_load_f=c_load,
                t_pd_model_s=t_pd,
                tau_out_s=imp_row.tau_out_s(),
            )
        )
    return CloadDelayTable(rows=tuple(rows), overdrive_v=overdrive_v)


def plot_delay(waveform: DelayWaveform, path: Path) -> Path:
    """Plot delay bench waveforms and save SVG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(3, 1, figsize=(10, 7), sharex=True)

    t_ns = waveform["time_s"] * 1e9
    axes[0].plot(t_ns, waveform["vip_v"], color="#0033cc", linewidth=2.0)
    axes[0].set_ylabel("vip (V)")
    axes[0].set_title(
        f"Delay bench — t_pd measured {waveform['t_pd_measured_s'] * 1e12:.1f} ps "
        f"(model {waveform['t_pd_model_s'] * 1e12:.1f} ps)"
    )
    _apply_simple_style(axes[0])

    axes[1].plot(t_ns, waveform["clk"], color="#7f3fbf", linewidth=2.0)
    axes[1].set_ylabel("clk")
    _apply_simple_style(axes[1])

    axes[2].plot(t_ns, waveform["v_out_v"], color="#cc0000", linewidth=2.0)
    axes[2].set_xlabel("time (ns)")
    axes[2].set_ylabel("v_out (V)")
    _apply_simple_style(axes[2])

    fig.tight_layout()
    fig.savefig(path, format="svg")
    plt.close(fig)
    return path


def plot_delay_vs_cload(table: CloadDelayTable, path: Path) -> Path:
    """Plot t_pd versus C_load and save SVG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    c_load_ff = np.array([row.c_load_f for row in table.rows], dtype=np.float64) * 1e15
    t_pd_ps = np.array([row.t_pd_model_s for row in table.rows], dtype=np.float64) * 1e12

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(c_load_ff, t_pd_ps, "o-", color="#0033cc", linewidth=2.0, markersize=8)
    ax.set_xlabel("C_load (fF)")
    ax.set_ylabel("t_pd (ps)")
    ax.set_title(f"t_pd vs C_load — overdrive {table.overdrive_v * 1e3:.1f} mV")
    _apply_simple_style(ax)

    fig.tight_layout()
    fig.savefig(path, format="svg")
    plt.close(fig)
    return path

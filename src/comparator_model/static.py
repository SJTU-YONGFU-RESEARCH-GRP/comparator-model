"""Static trip-point and hysteresis sweeps."""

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
    apply_hysteresis,
    comparator_step,
    effective_differential,
)


class TripWaveform(TypedDict):
    """Trip sweep waveform bundle."""

    vip_v: NDArray[np.float64]
    v_out_v: NDArray[np.float64]
    v_diff_v: NDArray[np.float64]
    time_s: NDArray[np.float64]
    clk: NDArray[np.float64]


class HysteresisWaveform(TypedDict):
    """Hysteresis sweep waveform bundle."""

    vip_v: NDArray[np.float64]
    v_out_up_v: NDArray[np.float64]
    v_out_dn_v: NDArray[np.float64]
    v_trip_up_v: float
    v_trip_dn_v: float
    hysteresis_measured_v: float


@dataclass(frozen=True)
class TripMetrics:
    """Trip-point metrics from a monotonic sweep."""

    v_trip_v: float
    v_ref_expected_v: float
    offset_error_v: float
    offset_error_lsb: float


def _v_out_threshold(cfg: ComparatorConfig) -> float:
    """Return 50 % output crossing level (V)."""
    return 0.5 * (cfg.voh_v + cfg.vol_v)


def _trip_vip_at_crossing(
    vip: NDArray[np.float64],
    v_out: NDArray[np.float64],
    *,
    idx: int,
) -> float:
    """Interpolate ``vip`` at an output threshold crossing index."""
    return float(0.5 * (vip[idx] + vip[idx + 1]))


def _detect_trip_vip_rising(
    vip: NDArray[np.float64],
    v_out: NDArray[np.float64],
    cfg: ComparatorConfig,
) -> float:
    """Find vip where v_out first rises through the 50 % threshold."""
    threshold = _v_out_threshold(cfg)
    rising = np.where((v_out[1:] >= threshold) & (v_out[:-1] < threshold))[0]
    if len(rising) > 0:
        return _trip_vip_at_crossing(vip, v_out, idx=int(rising[0]))
    return float(vip[len(vip) // 2])


def _detect_trip_vip_falling(
    vip: NDArray[np.float64],
    v_out: NDArray[np.float64],
    cfg: ComparatorConfig,
) -> float:
    """Find vip where v_out first falls through the 50 % threshold."""
    threshold = _v_out_threshold(cfg)
    falling = np.where((v_out[1:] < threshold) & (v_out[:-1] >= threshold))[0]
    if len(falling) > 0:
        return _trip_vip_at_crossing(vip, v_out, idx=int(falling[0]))
    return float(vip[len(vip) // 2])


def _detect_trip_vip(vip: NDArray[np.float64], v_out: NDArray[np.float64], cfg: ComparatorConfig) -> float:
    """Find vip where v_out first crosses the 50 % threshold (rising, else falling)."""
    threshold = _v_out_threshold(cfg)
    rising = np.where((v_out[1:] >= threshold) & (v_out[:-1] < threshold))[0]
    if len(rising) > 0:
        return _trip_vip_at_crossing(vip, v_out, idx=int(rising[0]))
    falling = np.where((v_out[1:] < threshold) & (v_out[:-1] >= threshold))[0]
    if len(falling) > 0:
        return _trip_vip_at_crossing(vip, v_out, idx=int(falling[0]))
    return float(vip[len(vip) // 2])


def simulate_trip_sweep(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    vip_span_v: float = 0.2,
    num_points: int = 500,
) -> TripWaveform:
    """Simulate a slow vip ramp to locate the trip voltage.

    Args:
        cfg: Comparator configuration.
        imp: Impairment configuration.
        vip_span_v: Half-span around the expected trip (V).
        num_points: Number of sweep samples.

    Returns:
        Waveform dict with ``vip_v``, ``v_out_v``, ``v_diff_v``, ``time_s``, ``clk``.
    """
    vref = cfg.effective_vref_v(cfg.flash_index)
    vip = np.linspace(vref - vip_span_v, vref + vip_span_v, num_points, dtype=np.float64)
    vin = np.full(num_points, cfg.vref_v, dtype=np.float64)
    dt = 1.0 / cfg.fs_hz if cfg.fs_hz > 0.0 else 1.0e-6
    time_s = np.arange(num_points, dtype=np.float64) * dt
    clk = clock_pulse_waveform(time_s, cfg.fs_hz) if cfg.mode != ComparatorMode.CONTINUOUS else np.zeros(
        num_points, dtype=np.float64
    )

    v_out = np.zeros(num_points, dtype=np.float64)
    v_diff_arr = np.zeros(num_points, dtype=np.float64)
    state = ComparatorState()
    for idx in range(num_points):
        # Coarse 1/fs grid: one conversion per sample (matches adc-model static capture).
        clk_rising = True
        state, result = comparator_step(
            float(vip[idx]),
            float(vin[idx]),
            cfg,
            imp,
            state,
            clk_rising=clk_rising,
        )
        v_out[idx] = state.prev_v_out
        if result.decided:
            v_diff_arr[idx] = result.v_diff_eff
        else:
            raw = effective_differential(
                float(vip[idx]), float(vin[idx]), cfg, imp, index=cfg.flash_index
            )
            v_diff_arr[idx] = apply_hysteresis(raw, state.prev_decision, imp.hysteresis_v)

    return TripWaveform(
        vip_v=vip,
        v_out_v=v_out,
        v_diff_v=v_diff_arr,
        time_s=time_s,
        clk=clk,
    )


def compute_trip_metrics(waveform: TripWaveform, cfg: ComparatorConfig) -> TripMetrics:
    """Extract trip voltage and offset error from a sweep waveform.

    Args:
        waveform: Output of :func:`simulate_trip_sweep`.
        cfg: Comparator configuration for reference and LSB scaling.

    Returns:
        TripMetrics with offset in volts and LSB (when ``lsb_v > 0``).
    """
    v_trip = _detect_trip_vip(waveform["vip_v"], waveform["v_out_v"], cfg)
    v_ref = cfg.effective_vref_v(cfg.flash_index)
    offset_error_v = v_trip - v_ref
    offset_error_lsb = offset_error_v / cfg.lsb_v if cfg.lsb_v > 0.0 else 0.0
    return TripMetrics(
        v_trip_v=v_trip,
        v_ref_expected_v=v_ref,
        offset_error_v=offset_error_v,
        offset_error_lsb=offset_error_lsb,
    )


def simulate_hysteresis_sweep(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    vip_span_v: float = 0.2,
    num_points: int = 500,
) -> HysteresisWaveform:
    """Sweep vip up then down to measure hysteresis width.

    Returns:
        Waveform with separate up/down ``v_out`` traces and measured width (V).
    """
    vref = cfg.effective_vref_v(cfg.flash_index)
    vip_up = np.linspace(vref - vip_span_v, vref + vip_span_v, num_points, dtype=np.float64)
    vip_dn = vip_up[::-1].copy()
    vin = cfg.vref_v

    def _run_sweep(vip: NDArray[np.float64], start_state: ComparatorState) -> tuple[NDArray[np.float64], ComparatorState]:
        v_out = np.zeros(len(vip), dtype=np.float64)
        state = start_state
        for idx, vip_val in enumerate(vip):
            state, _ = comparator_step(float(vip_val), vin, cfg, imp, state, clk_rising=True)
            v_out[idx] = state.prev_v_out
        return v_out, state

    v_out_up, state_up = _run_sweep(vip_up, ComparatorState(prev_decision=-1, prev_v_out=cfg.vol_v))
    v_out_dn, _ = _run_sweep(vip_dn, ComparatorState(prev_decision=state_up.prev_decision, prev_v_out=state_up.prev_v_out))

    v_trip_up = _detect_trip_vip_rising(vip_up, v_out_up, cfg)
    v_trip_dn = _detect_trip_vip_falling(vip_dn, v_out_dn, cfg)
    width = abs(v_trip_up - v_trip_dn)

    return HysteresisWaveform(
        vip_v=vip_up,
        v_out_up_v=v_out_up,
        v_out_dn_v=v_out_dn,
        v_trip_up_v=v_trip_up,
        v_trip_dn_v=v_trip_dn,
        hysteresis_measured_v=width,
    )


def hysteresis_from_concatenated_waveform(
    vip: NDArray[np.float64],
    v_out: NDArray[np.float64],
    cfg: ComparatorConfig,
    *,
    num_points: int,
) -> HysteresisWaveform:
    """Build hysteresis metrics from an up-then-down SPICE waveform.

    Args:
        vip: Concatenated vip samples (up sweep followed by down sweep).
        v_out: Comparator output samples aligned with ``vip``.
        cfg: Comparator configuration.
        num_points: Samples in each sweep leg.

    Returns:
        HysteresisWaveform with measured trip points and width.
    """
    if num_points <= 0 or len(vip) < 2 * num_points:
        msg = f"Expected at least {2 * num_points} samples, got {len(vip)}"
        raise ValueError(msg)

    vip_up = vip[:num_points]
    v_out_up = v_out[:num_points]
    vip_dn_leg = vip[num_points : 2 * num_points]
    v_out_dn = v_out[num_points : 2 * num_points]
    v_trip_up = _detect_trip_vip_rising(vip_up, v_out_up, cfg)
    v_trip_dn = _detect_trip_vip_falling(vip_dn_leg, v_out_dn, cfg)
    width = abs(v_trip_up - v_trip_dn)

    return HysteresisWaveform(
        vip_v=vip_up,
        v_out_up_v=v_out_up,
        v_out_dn_v=v_out_dn,
        v_trip_up_v=v_trip_up,
        v_trip_dn_v=v_trip_dn,
        hysteresis_measured_v=width,
    )


def _apply_simple_style(ax: plt.Axes) -> None:
    """Apply minimal matplotlib axis styling."""
    ax.grid(alpha=0.35)
    ax.tick_params(axis="both", labelsize=10)


def plot_trip_sweep(
    waveform: TripWaveform,
    cfg: ComparatorConfig,
    path: Path,
    *,
    metrics: TripMetrics | None = None,
) -> Path:
    """Plot trip sweep and save SVG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

    axes[0].plot(waveform["vip_v"] * 1e3, waveform["v_out_v"], color="#0033cc", linewidth=2.0)
    axes[0].set_ylabel("v_out (V)")
    title = "Comparator trip sweep"
    if metrics is not None:
        title += f" — offset {metrics.offset_error_v * 1e3:.3f} mV"
    axes[0].set_title(title)
    _apply_simple_style(axes[0])

    axes[1].plot(waveform["vip_v"] * 1e3, waveform["v_diff_v"] * 1e3, color="#cc0000", linewidth=2.0)
    axes[1].set_xlabel("vip (mV)")
    axes[1].set_ylabel("v_diff_eff (mV)")
    _apply_simple_style(axes[1])

    fig.tight_layout()
    fig.savefig(path, format="svg")
    plt.close(fig)
    return path


def plot_hysteresis(
    waveform: HysteresisWaveform,
    path: Path,
) -> Path:
    """Plot hysteresis up/down traces and save SVG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 5))

    vip_mv = waveform["vip_v"] * 1e3
    ax.plot(vip_mv, waveform["v_out_up_v"], color="#0033cc", linewidth=2.0, label="sweep up")
    ax.plot(vip_mv, waveform["v_out_dn_v"], color="#cc0000", linewidth=2.0, label="sweep down")
    ax.set_xlabel("vip (mV)")
    ax.set_ylabel("v_out (V)")
    ax.set_title(f"Hysteresis sweep — measured {waveform['hysteresis_measured_v'] * 1e3:.3f} mV")
    ax.legend()
    _apply_simple_style(ax)

    fig.tight_layout()
    fig.savefig(path, format="svg")
    plt.close(fig)
    return path

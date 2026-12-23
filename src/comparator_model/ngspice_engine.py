"""ngspice testbench generation and execution for comparator benches."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from comparator_model.config import (
    BenchSweepConfig,
    CapturePolicy,
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
    PortStyle,
)
from comparator_model.io import (
    clock_pulse_waveform,
    package_root,
    read_waveform_csv,
    read_waveform_wrdata,
    rising_edge_indices,
    write_waveform_csv,
)
from comparator_model.model import (
    ComparatorState,
    apply_hysteresis,
    comparator_step,
    effective_differential,
)


@dataclass(frozen=True)
class NgspiceRunResult:
    """Artifacts produced by an ngspice simulation."""

    netlist_path: Path
    wrdata_path: Path
    log_path: Path
    csv_path: Path
    include_dir: Path


class NgspiceNotFoundError(RuntimeError):
    """Raised when the ``ngspice`` executable is not on PATH."""


def find_ngspice_executable() -> str | None:
    """Return the ngspice binary path, or None when not installed."""
    for name in ("ngspice", "ngspice-shared"):
        found = shutil.which(name)
        if found:
            return found
    return None


def require_ngspice() -> str:
    """Return the ngspice binary path or raise ``NgspiceNotFoundError``."""
    found = find_ngspice_executable()
    if found is None:
        raise NgspiceNotFoundError(
            "ngspice not found on PATH. Install ngspice or use the Python engine."
        )
    return found


def _format_value(value: float | int) -> str:
    if isinstance(value, int):
        return str(value)
    return f"{value:.12g}"


def _mode_id(cfg: ComparatorConfig) -> int:
    return {
        ComparatorMode.CONTINUOUS: 0,
        ComparatorMode.CLOCKED: 1,
        ComparatorMode.LATCHED: 2,
    }[cfg.mode]


def _port_style_id(cfg: ComparatorConfig) -> int:
    return 0 if cfg.port_style == PortStyle.DIFFERENTIAL else 1


def _comparator_param_block(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    zero_delay: bool = False,
) -> str:
    t_pd_min = 0.0 if zero_delay else imp.t_pd_min_s
    k_rc = 0.0 if zero_delay else imp.k_rc
    k_od = 0.0 if zero_delay else imp.k_od
    return f"""
.param MODE={_mode_id(cfg)}
.param PORT_STYLE={_port_style_id(cfg)}
.param OFFSET_V={_format_value(imp.offset_v)}
.param HYSTERESIS_V={_format_value(imp.hysteresis_v)}
.param VREF_V={_format_value(cfg.effective_vref_v())}
.param VOH_V={_format_value(cfg.voh_v)}
.param VOL_V={_format_value(cfg.vol_v)}
.param R_OUT_OHM={_format_value(imp.r_out_ohm)}
.param C_LOAD_F={_format_value(imp.c_load_f)}
.param T_PD_MIN={_format_value(t_pd_min)}
.param K_RC={_format_value(k_rc)}
.param K_OD={_format_value(k_od)}
.param V_OD_MIN={_format_value(imp.v_od_min_v)}
.param KICKBACK_Q={_format_value(imp.kickback_coulombs)}
.param CIN_P={_format_value(imp.cin_p_f)}
.param CIN_N={_format_value(imp.cin_n_f)}
.param SIGMA_NOISE={_format_value(imp.sigma_noise_v)}
.param THRESHOLD_OFFSET_V={_format_value(imp.threshold_offset_at(cfg.flash_index))}
.param T_RESOLVE_0={_format_value(imp.t_resolve_0_s)}
.param K_META={_format_value(imp.k_meta)}
.param V_META={_format_value(imp.v_meta_v)}
.param FS={_format_value(cfg.fs_hz)}
.param DT={_format_value(1.0 / cfg.fs_hz if cfg.fs_hz > 0.0 else 1.0e-6)}
""".strip()


def _continuous_cfg(cfg: ComparatorConfig) -> ComparatorConfig:
    """Return a continuous-mode config for native kickback benches."""
    return replace(cfg, mode=ComparatorMode.CONTINUOUS)


def _hysteresis_render_cfg(cfg: ComparatorConfig) -> ComparatorConfig:
    """Return continuous-mode config for native hysteresis on stepwise PWL ramps."""
    return _continuous_cfg(cfg)


def _comparator_diff_only_block() -> str:
    """Export ``v_diff`` only; decisions finish in Python (hysteresis sweep)."""
    return """
* Comparator input front-end (v_diff export for Python replay)
Bv_diff v_diff 0 V={
+  (PORT_STYLE==0)
+    ? (V(vip)-V(vin)-OFFSET_V-THRESHOLD_OFFSET_V)
+    : (V(vip)-VREF_V-OFFSET_V-THRESHOLD_OFFSET_V)
+ }
Vclk clk 0 PULSE(0 1 0 100p 100p {0.5/FS} {1/FS})
""".strip()


def _grid_sampled_clk_source(
    fs_hz: float,
    *,
    clk_delay_frac: float = 0.0,
) -> str:
    """Render a clock; optional delay fraction of ``1/fs_hz`` for grid sampling."""
    if fs_hz <= 0.0:
        return "Vclk clk 0 PULSE(0 1 0 100p 100p 0.5e-6 1e-6)"
    period = 1.0 / fs_hz
    width = 0.5 * period
    delay = clk_delay_frac * period
    return (
        f"Vclk clk 0 PULSE(0 1 {_format_value(delay)} 100p 100p "
        f"{_format_value(width)} {_format_value(period)})"
    )


def _comparator_behavioral_block(
    *,
    fs_hz: float = 1e6,
    clk_delay_frac: float = 0.0,
    instant_output: bool = False,
) -> str:
    """Render ngspice behavioral comparator blocks."""
    clk_source = _grid_sampled_clk_source(fs_hz, clk_delay_frac=clk_delay_frac)
    if instant_output:
        output_chain = """
Bv_out v_out 0 V={ (V(v_out_logic)>0.5) ? VOH_V : VOL_V }
""".strip()
    else:
        output_chain = """
Rout v_out_logic v_out_mid {R_OUT_OHM}
Cload v_out_mid 0 {C_LOAD_F}
Bv_out v_out 0 V={ (V(v_out_mid)>0.5*(VOH_V+VOL_V)) ? VOH_V : VOL_V }
""".strip()
    out_logic = """
Bv_diff_eff v_diff_eff 0 V={
+  V(v_diff) + tanh((V(v_hys)-0.5)*20)*HYSTERESIS_V/2
+ }
R_hys v_out_logic v_hys 100
C_hys v_hys 0 1p
Bv_out_logic v_out_logic 0 V={
+  (MODE==0)
+    ? ((V(v_diff_eff)>0) ? 1 : 0)
+    : (
+        (V(clk)>0.5 && V(clk,1)<=0.5)
+          ? ((V(v_diff_eff)>0) ? 1 : ((V(v_diff_eff)<0) ? 0 : (V(v_out_logic,1)>0.5 ? 1 : 0)))
+          : (V(v_out_logic,1)>0.5 ? 1 : 0)
+      )
+ }
""".strip()
    return f"""
* Behavioral comparator front-end (matches veriloga/configurable_comparator.va)
Bv_diff v_diff 0 V={{
+  (PORT_STYLE==0)
+    ? (V(vip)-V(vin)-OFFSET_V-THRESHOLD_OFFSET_V)
+    : (V(vip)-VREF_V-OFFSET_V-THRESHOLD_OFFSET_V)
+ }}
{out_logic}
{output_chain}
{clk_source}
""".strip()


def _comparator_kickback_attachments() -> str:
    """Extra elements for kickback benches (soft input nodes required)."""
    return """
Cinp vip 0 {CIN_P}
Cinn vin 0 {CIN_N}
Bkick_p vip 0 I={
+  (abs(KICKBACK_Q)>0 && CIN_P>0)
+    ? (-KICKBACK_Q/CIN_P) * (
+        (V(v_out_logic)>0.5 && V(v_out_logic,1)<=0.5) ? 1 :
+        (V(v_out_logic)<=0.5 && V(v_out_logic,1)>0.5) ? -1 : 0
+      ) / max(DT, 1e-15)
+    : 0
+ }
Bkick_n vin 0 I={
+  (abs(KICKBACK_Q)>0 && CIN_N>0)
+    ? (KICKBACK_Q/CIN_N) * (
+        (V(v_out_logic)>0.5 && V(v_out_logic,1)<=0.5) ? 1 :
+        (V(v_out_logic)<=0.5 && V(v_out_logic,1)>0.5) ? -1 : 0
+      ) / max(DT, 1e-15)
+    : 0
+ }
""".strip()


def _render_pwl_source(
    name: str,
    node: str,
    time: NDArray[np.float64],
    values: NDArray[np.float64],
) -> str:
    points = [f"+ {t:.12e} {v:.12e}" for t, v in zip(time, values)]
    return f"{name} {node} 0 PWL(\n" + "\n".join(points) + "\n+ )"


def _stepwise_pwl_pairs(
    time: NDArray[np.float64],
    values: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Return PWL breakpoints holding ``values[i]`` constant over ``[time[i], time[i+1])``."""
    eps = 1e-15
    t_out: list[float] = []
    v_out: list[float] = []
    for idx, (t_val, v_val) in enumerate(zip(time, values)):
        t_out.append(float(t_val))
        v_out.append(float(v_val))
        if idx + 1 < len(time):
            t_hold = float(time[idx + 1]) - eps
            if t_hold > t_val:
                t_out.append(t_hold)
                v_out.append(float(v_val))
    return (
        np.asarray(t_out, dtype=np.float64),
        np.asarray(v_out, dtype=np.float64),
    )


def _render_stepwise_pwl_source(
    name: str,
    node: str,
    time: NDArray[np.float64],
    values: NDArray[np.float64],
) -> str:
    t_pairs, v_pairs = _stepwise_pwl_pairs(time, values)
    return _render_pwl_source(name, node, t_pairs, v_pairs)


def ngspice_needs_finalize(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    netlist_stem: str,
) -> bool:
    """Return True when ngspice waveforms need Python decision replay.

    Hysteresis uses native ``v_diff`` export plus Python replay (ngspice B-sources
    cannot match VA ``@(cross)``/clocked sampling on long ramps). Kickback uses
    native behavioral charge injection when ``kickback_coulombs`` is non-zero.
    """
    if netlist_stem == "kickback_step" and imp.kickback_coulombs != 0.0:
        return False
    if netlist_stem == "hysteresis_sweep":
        return True
    return _needs_python_finalize(cfg, imp, netlist_stem=netlist_stem)


def _resample_waveform_uniform(
    waveform: dict[str, NDArray[np.float64]],
    fs_hz: float,
) -> dict[str, NDArray[np.float64]]:
    """Resample exported SPICE columns onto a uniform ``1/fs`` grid."""
    if fs_hz <= 0.0 or len(waveform.get("time", [])) <= 1:
        return waveform
    time_src = waveform["time"]
    dt_nom = 1.0 / fs_hz
    t_end = float(time_src[-1])
    time_uniform = np.arange(0.0, t_end + 0.5 * dt_nom, dt_nom, dtype=np.float64)
    resampled: dict[str, NDArray[np.float64]] = {"time": time_uniform}
    for key in ("vip", "vin", "clk", "v_out", "v_diff"):
        if key in waveform:
            resampled[key] = np.interp(time_uniform, time_src, waveform[key])
    return resampled


def _resample_native_bench_waveform(
    waveform: dict[str, NDArray[np.float64]],
    fs_hz: float,
) -> dict[str, NDArray[np.float64]]:
    """Resample native benches; hold digital ``v_out`` at grid edges (no interp smear)."""
    if fs_hz <= 0.0 or len(waveform.get("time", [])) <= 1:
        return waveform
    time_src = waveform["time"]
    dt_nom = 1.0 / fs_hz
    t_end = float(time_src[-1])
    time_uniform = np.arange(0.0, t_end + 0.5 * dt_nom, dt_nom, dtype=np.float64)
    resampled: dict[str, NDArray[np.float64]] = {"time": time_uniform}
    for key in ("vip", "vin", "clk", "v_diff"):
        if key in waveform:
            resampled[key] = np.interp(time_uniform, time_src, waveform[key])
    if "v_out" in waveform:
        src = waveform["v_out"]
        idx = np.searchsorted(time_src, time_uniform, side="right") - 1
        idx = np.clip(idx, 0, len(src) - 1)
        resampled["v_out"] = src[idx].astype(np.float64)
    return resampled


def _needs_python_finalize(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    netlist_stem: str | None = None,
) -> bool:
    """Return True when decision must finish in Python for seed / clock parity."""
    if netlist_stem == "kickback_step":
        return False
    return (
        cfg.mode != ComparatorMode.CONTINUOUS
        or imp.sigma_noise_v > 0.0
        or imp.hysteresis_v > 0.0
        or imp.kickback_coulombs != 0.0
    )


def _finalize_comparator_waveform(
    waveform: dict[str, NDArray[np.float64]],
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    capture_policy: CapturePolicy = CapturePolicy.CLOCK_EDGES,
) -> dict[str, NDArray[np.float64]]:
    """Replay comparator decisions on exported ngspice waveforms."""
    time = waveform["time"]
    vip = waveform["vip"]
    vin = waveform.get("vin", np.full_like(vip, cfg.vref_v))
    clk = waveform.get("clk")

    if capture_policy == CapturePolicy.STATIC_RAMP and cfg.fs_hz > 0.0 and len(time) > 1:
        dt_nom = 1.0 / cfg.fs_hz
        t_end = float(waveform["time"][-1])
        time = np.arange(0.0, t_end + 0.5 * dt_nom, dt_nom, dtype=np.float64)
        vip = np.interp(time, waveform["time"], waveform["vip"])
        vin = np.interp(time, waveform["time"], vin)
        clk = None

    if clk is None:
        clk = clock_pulse_waveform(time, cfg.fs_hz)

    state = ComparatorState(prev_v_out=cfg.vol_v)
    v_out = np.full(len(time), cfg.vol_v, dtype=np.float64)
    v_diff_arr = np.zeros(len(time), dtype=np.float64)
    instant_output = capture_policy == CapturePolicy.STATIC_RAMP
    update_times: list[float] = [float(time[0]) if len(time) else 0.0]
    update_levels: list[float] = [cfg.vol_v]
    clocked = cfg.mode != ComparatorMode.CONTINUOUS
    if not clocked or instant_output:
        edge_set = set(range(len(time)))
    else:
        edge_set = set(int(i) for i in rising_edge_indices(clk))

    for idx in range(len(time)):
        clk_rising = idx in edge_set if clocked else True
        state, result = comparator_step(
            float(vip[idx]),
            float(vin[idx]),
            cfg,
            imp,
            state,
            clk_rising=clk_rising,
        )
        if result.decided:
            v_diff_arr[idx] = result.v_diff_eff
            if instant_output:
                v_out[idx] = state.prev_v_out
            else:
                t_delay = result.t_pd_s
                if cfg.mode == ComparatorMode.LATCHED:
                    t_delay += result.t_resolve_s
                update_times.append(float(time[idx]) + t_delay)
                update_levels.append(result.v_out)
        else:
            raw = effective_differential(
                float(vip[idx]),
                float(vin[idx]),
                cfg,
                imp,
                index=cfg.flash_index,
            )
            v_diff_arr[idx] = apply_hysteresis(raw, state.prev_decision, imp.hysteresis_v)
            if instant_output:
                v_out[idx] = state.prev_v_out

    if not instant_output:
        update_times_arr = np.asarray(update_times, dtype=np.float64)
        level_idx = np.searchsorted(update_times_arr, time, side="right") - 1
        level_idx = np.clip(level_idx, 0, len(update_levels) - 1)
        v_out = np.asarray([update_levels[i] for i in level_idx], dtype=np.float64)

    return {
        "time": time,
        "vip": vip,
        "vin": vin,
        "clk": clk,
        "v_diff": v_diff_arr,
        "v_out": v_out,
    }


def render_trip_sweep_netlist(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    bench: BenchSweepConfig | None = None,
) -> str:
    """Render the ngspice trip / offset sweep netlist."""
    sweep = bench or BenchSweepConfig()
    vref = cfg.effective_vref_v()
    num_points = sweep.vip_points
    t_stop = num_points / cfg.fs_hz
    dt = 1.0 / cfg.fs_hz
    time = np.arange(num_points, dtype=np.float64) * dt
    vip = np.linspace(vref - sweep.vip_span_v, vref + sweep.vip_span_v, num_points)
    vin = np.full(num_points, cfg.vref_v, dtype=np.float64)
    vip_source = _render_pwl_source("Vvip", "vip", time, vip)
    vin_source = _render_pwl_source("Vvin", "vin", time, vin)
    stop_before_finalize = ngspice_needs_finalize(cfg, imp, netlist_stem="trip_sweep")
    comparator_block = (
        _comparator_diff_only_block()
        if stop_before_finalize
        else _comparator_behavioral_block(fs_hz=cfg.fs_hz)
    )
    wrdata_signals = (
        "v(vip) v(vin) v(clk) v(v_diff)"
        if stop_before_finalize
        else "v(vip) v(vin) v(clk) v(v_out)"
    )

    return f"""
* Trip / offset sweep for configurable comparator (ngspice behavioral)
* Reference model: veriloga/configurable_comparator.va
{_comparator_param_block(cfg, imp)}
.param VIP_SPAN={_format_value(sweep.vip_span_v)}
.param VIP_POINTS={num_points}
.param DT={dt}
.param TSTOP={t_stop}

.options delmax={dt:.12e} maxstep={dt:.12e}
{vip_source}
{vin_source}
{comparator_block}

.control
tran {dt:.12e} {t_stop:.12e}
set wr_singlescale
wrdata $wrdata {wrdata_signals}
.endc
.end
""".strip()


def render_delay_step_netlist(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    bench: BenchSweepConfig | None = None,
) -> str:
    """Render the ngspice propagation-delay step netlist."""
    sweep = bench or BenchSweepConfig()
    vref = cfg.effective_vref_v()
    overdrive = sweep.overdrive_v
    num_periods = sweep.num_periods
    dt = 1.0 / cfg.fs_hz / 20.0
    t_stop = num_periods / cfg.fs_hz
    t_step = 1.0 / cfg.fs_hz
    time = np.arange(0.0, t_stop + dt, dt, dtype=np.float64)
    vip = np.full(len(time), vref, dtype=np.float64)
    vip[time >= t_step] = vref + overdrive
    vin = np.full(len(time), cfg.vref_v, dtype=np.float64)
    vip_source = _render_pwl_source("Vvip", "vip", time, vip)
    vin_source = _render_pwl_source("Vvin", "vin", time, vin)
    stop_before_finalize = ngspice_needs_finalize(cfg, imp, netlist_stem="delay_step")
    comparator_block = (
        _comparator_diff_only_block()
        if stop_before_finalize
        else _comparator_behavioral_block(fs_hz=cfg.fs_hz)
    )
    wrdata_signals = (
        "v(vip) v(vin) v(clk) v(v_diff)"
        if stop_before_finalize
        else "v(vip) v(vin) v(clk) v(v_out)"
    )

    return f"""
* Propagation-delay step bench for configurable comparator (ngspice behavioral)
* Reference model: veriloga/configurable_comparator.va
{_comparator_param_block(cfg, imp)}
.param OVERDRIVE_V={_format_value(overdrive)}
.param T_STEP={t_step}
.param DT={dt}
.param TSTOP={t_stop}

.options delmax={dt:.12e} maxstep={dt:.12e}
{vip_source}
{vin_source}
{comparator_block}

.control
tran {dt:.12e} {t_stop:.12e}
set wr_singlescale
wrdata $wrdata {wrdata_signals}
.endc
.end
""".strip()


def render_hysteresis_sweep_netlist(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    bench: BenchSweepConfig | None = None,
) -> str:
    """Render the ngspice hysteresis up/down sweep netlist (native v_diff export)."""
    sweep = bench or BenchSweepConfig()
    hyst_cfg = _hysteresis_render_cfg(cfg)
    vref = hyst_cfg.effective_vref_v()
    num_points = sweep.vip_points
    dt = 1.0 / hyst_cfg.fs_hz
    vip_up = np.linspace(vref - sweep.vip_span_v, vref + sweep.vip_span_v, num_points)
    vip_dn = vip_up[::-1]
    time_up = np.arange(num_points, dtype=np.float64) * dt
    time_dn = np.arange(num_points, 2 * num_points, dtype=np.float64) * dt
    time = np.concatenate([time_up, time_dn])
    vip = np.concatenate([vip_up, vip_dn])
    vin = np.full(len(time), hyst_cfg.vref_v, dtype=np.float64)
    t_stop = (2 * num_points - 1) * dt
    vip_source = _render_stepwise_pwl_source("Vvip", "vip", time, vip)
    vin_source = _render_pwl_source("Vvin", "vin", time, vin)

    return f"""
* Hysteresis up/down sweep (ngspice v_diff export + Python replay)
{_comparator_param_block(hyst_cfg, imp)}
.param VIP_SPAN={_format_value(sweep.vip_span_v)}
.param VIP_POINTS={num_points}
.param DT={dt}
.param TSTOP={t_stop}

.options delmax={dt:.12e} maxstep={dt:.12e}
{vip_source}
{vin_source}
{_comparator_diff_only_block()}

.control
tran {dt:.12e} {t_stop:.12e}
set wr_singlescale
wrdata $wrdata v(vip) v(vin) v(clk) v(v_diff)
.endc
.end
""".strip()



def render_kickback_step_netlist(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    vip_near_trip_v: float | None = None,
) -> str:
    """Render the ngspice kickback toggle bench (continuous mode, soft input)."""
    kb_cfg = _continuous_cfg(cfg)
    vref = kb_cfg.effective_vref_v()
    if vip_near_trip_v is None:
        vip_hi = (
            vref
            + imp.offset_v
            + imp.threshold_offset_at(kb_cfg.flash_index)
            + 1e-6
        )
    else:
        vip_hi = vip_near_trip_v
    vip_lo = vip_hi - 2e-6
    dt = 1.0 / kb_cfg.fs_hz
    t_hold = 2.0 * dt
    t_step = t_hold
    t_stop = 4.0 * dt
    time = np.array([0.0, t_hold, t_step, t_stop], dtype=np.float64)
    vip_stim = np.array([vip_hi, vip_hi, vip_lo, vip_lo], dtype=np.float64)
    vin = np.full_like(time, kb_cfg.vref_v)
    vip_stim_source = _render_pwl_source("Vvip_stim", "vip_stim", time, vip_stim)
    vin_source = _render_pwl_source("Vvin", "vin", time, vin)

    return f"""
* Kickback toggle bench (ngspice behavioral, soft input + charge)
{_comparator_param_block(kb_cfg, imp)}
.param RIN_KB=1e6
.param VIP_HI={_format_value(vip_hi)}
.param VIP_LO={_format_value(vip_lo)}
.param T_STEP={t_step}
.param DT={dt}
.param TSTOP={t_stop}

.options cshunt=1e-12 delmax={dt / 20.0:.12e} maxstep={dt / 20.0:.12e}
.ic V(vip)={{VIP_HI}} V(v_out_logic)=1 V(v_out)={{VOH_V}}
{vip_stim_source}
Rin_kb vip_stim vip {{RIN_KB}}
{vin_source}
{_comparator_behavioral_block(fs_hz=kb_cfg.fs_hz, instant_output=True)}
{_comparator_kickback_attachments()}

.control
tran {dt / 20.0:.12e} {t_stop:.12e} UIC
set wr_singlescale
wrdata $wrdata v(vip) v(vin) v(clk) v(v_out)
.endc
.end
""".strip()



def _substitute_run_paths(netlist: str, wrdata_path: Path) -> str:
    return netlist.replace("$wrdata", str(wrdata_path.resolve()))


def run_ngspice_netlist(
    *,
    netlist_text: str,
    netlist_path: Path,
    wrdata_path: Path,
    csv_path: Path,
    log_path: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
) -> NgspiceRunResult:
    """Write, execute, and convert an ngspice netlist."""
    include_dir = netlist_path.parent / "includes"
    netlist_path.parent.mkdir(parents=True, exist_ok=True)
    include_dir.mkdir(parents=True, exist_ok=True)
    wrdata_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = _substitute_run_paths(netlist_text, wrdata_path)
    netlist_path.write_text(rendered, encoding="utf-8")

    executable = require_ngspice()
    cmd = [executable, "-b", str(netlist_path.resolve())]
    header = [
        f"# ngspice simulation log: {netlist_path.name}",
        f"Generated: {datetime.now(tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        "Engine: ngspice behavioral netlist (reference: configurable_comparator.va)",
        f"Netlist: {netlist_path.resolve()}",
        f"Command: {' '.join(cmd)}",
        "",
    ]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log_file:
        log_file.write("\n".join(header))
        log_file.flush()
        result = subprocess.run(
            cmd,
            cwd=netlist_path.parent,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )
    if not wrdata_path.is_file() or wrdata_path.stat().st_size == 0:
        msg = (
            f"ngspice produced no wrdata output (exit {result.returncode}): "
            f"{netlist_path.name}"
        )
        raise RuntimeError(msg)

    stem = netlist_path.stem
    finalize = ngspice_needs_finalize(cfg, imp, netlist_stem=stem)
    analog_signal = "v_diff" if finalize else "v_out"
    waveform = read_waveform_wrdata(wrdata_path, analog_signal=analog_signal)
    if finalize:
        if stem in {"trip_sweep", "hysteresis_sweep"}:
            policy = CapturePolicy.STATIC_RAMP
            finalize_cfg = _continuous_cfg(cfg) if stem == "hysteresis_sweep" else cfg
        else:
            policy = CapturePolicy.CLOCK_EDGES
            finalize_cfg = cfg
        waveform = _finalize_comparator_waveform(
            waveform, finalize_cfg, imp, capture_policy=policy
        )
    else:
        resample_cfg = _continuous_cfg(cfg) if stem == "kickback_step" else cfg
        if stem in {"hysteresis_sweep", "kickback_step"}:
            waveform = _resample_native_bench_waveform(waveform, resample_cfg.fs_hz)
        else:
            waveform = _resample_waveform_uniform(waveform, resample_cfg.fs_hz)
        if "v_out" not in waveform:
            waveform["v_out"] = waveform.pop(analog_signal, np.zeros_like(waveform["time"]))
    write_waveform_csv(csv_path, waveform)
    _write_behavioral_snapshot(netlist_path.parent)
    return NgspiceRunResult(
        netlist_path=netlist_path.resolve(),
        wrdata_path=wrdata_path.resolve(),
        log_path=log_path.resolve(),
        csv_path=csv_path.resolve(),
        include_dir=include_dir.resolve(),
    )


def _write_behavioral_snapshot(netlist_dir: Path) -> None:
    snapshot = netlist_dir / "comparator_behavioral.inc"
    snapshot.write_text(_comparator_behavioral_block() + "\n", encoding="utf-8")


def run_trip_sweep_testbench(
    *,
    output_dir: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    bench: BenchSweepConfig | None = None,
    log_path: Path | None = None,
) -> dict[str, NDArray[np.float64]]:
    """Run the ngspice trip sweep and return waveform data."""
    netlist_dir = output_dir / "ngspice"
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_ngspice_netlist(
        netlist_text=render_trip_sweep_netlist(cfg, imp, bench=bench),
        netlist_path=netlist_dir / "trip_sweep.cir",
        wrdata_path=logs_dir / "ngspice_trip_sweep.wrdata",
        csv_path=output_dir / "trip_waveform.csv",
        log_path=log_path or logs_dir / "ngspice_trip_sweep.log",
        cfg=cfg,
        imp=imp,
    )
    return read_waveform_csv(result.csv_path)


def run_delay_step_testbench(
    *,
    output_dir: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    bench: BenchSweepConfig | None = None,
    log_path: Path | None = None,
) -> dict[str, NDArray[np.float64]]:
    """Run the ngspice delay step bench and return waveform data."""
    netlist_dir = output_dir / "ngspice"
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_ngspice_netlist(
        netlist_text=render_delay_step_netlist(cfg, imp, bench=bench),
        netlist_path=netlist_dir / "delay_step.cir",
        wrdata_path=logs_dir / "ngspice_delay_step.wrdata",
        csv_path=output_dir / "delay_waveform.csv",
        log_path=log_path or logs_dir / "ngspice_delay_step.log",
        cfg=cfg,
        imp=imp,
    )
    return read_waveform_csv(result.csv_path)


def run_hysteresis_sweep_testbench(
    *,
    output_dir: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    bench: BenchSweepConfig | None = None,
    log_path: Path | None = None,
) -> dict[str, NDArray[np.float64]]:
    """Run the ngspice hysteresis sweep and return waveform data."""
    netlist_dir = output_dir / "ngspice"
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_ngspice_netlist(
        netlist_text=render_hysteresis_sweep_netlist(cfg, imp, bench=bench),
        netlist_path=netlist_dir / "hysteresis_sweep.cir",
        wrdata_path=logs_dir / "ngspice_hysteresis_sweep.wrdata",
        csv_path=output_dir / "hysteresis_waveform.csv",
        log_path=log_path or logs_dir / "ngspice_hysteresis_sweep.log",
        cfg=cfg,
        imp=imp,
    )
    return read_waveform_csv(result.csv_path)


def run_kickback_step_testbench(
    *,
    output_dir: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    vip_near_trip_v: float | None = None,
    log_path: Path | None = None,
) -> dict[str, NDArray[np.float64]]:
    """Run the ngspice kickback toggle bench and return waveform data."""
    netlist_dir = output_dir / "ngspice"
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_ngspice_netlist(
        netlist_text=render_kickback_step_netlist(cfg, imp, vip_near_trip_v=vip_near_trip_v),
        netlist_path=netlist_dir / "kickback_step.cir",
        wrdata_path=logs_dir / "ngspice_kickback_step.wrdata",
        csv_path=output_dir / "kickback_waveform.csv",
        log_path=log_path or logs_dir / "ngspice_kickback_step.log",
        cfg=cfg,
        imp=imp,
    )
    return read_waveform_csv(result.csv_path)


def render_netlist_from_template(
    template_path: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    bench: BenchSweepConfig | None = None,
) -> str:
    """Render a repository template netlist with configuration parameters."""
    stem = template_path.stem
    if stem == "trip_sweep":
        return render_trip_sweep_netlist(cfg, imp, bench=bench)
    if stem == "delay_step":
        return render_delay_step_netlist(cfg, imp, bench=bench)
    if stem == "hysteresis_sweep":
        return render_hysteresis_sweep_netlist(cfg, imp, bench=bench)
    if stem == "kickback_step":
        return render_kickback_step_netlist(cfg, imp)
    msg = f"Unsupported ngspice template: {template_path.name}"
    raise ValueError(msg)


def default_template_dir() -> Path:
    return package_root() / "testbench" / "ngspice"

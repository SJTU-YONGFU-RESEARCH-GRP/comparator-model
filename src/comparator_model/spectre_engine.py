"""Cadence Spectre testbench runner and nutascii waveform export."""

from __future__ import annotations

import re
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
from comparator_model.io import package_root, read_waveform_csv, write_waveform_csv
from comparator_model.ngspice_engine import (
    _finalize_comparator_waveform,
    _needs_python_finalize,
)


class SpectreNotFoundError(RuntimeError):
    """Raised when the ``spectre`` executable is not on PATH."""


@dataclass(frozen=True)
class SpectreRunResult:
    """Artifacts produced by a Spectre simulation."""

    netlist_path: Path
    raw_path: Path
    log_path: Path
    csv_path: Path


_PARAMETER_LINE = re.compile(r"^parameters\s+(\w+)=(.*)$", re.MULTILINE)
_COMPARATOR_INCLUDE = re.compile(
    r'include\s+"\./testbench/spectre/comparator_include\.scs"\s*',
    re.IGNORECASE,
)
_TRIP_VVIP_SOURCE = re.compile(
    r"VVIP \(vip 0\) vsource type=pwl \\\n\s*wave=\[[^\]]+\]",
    re.DOTALL,
)
_HYST_VVIP_SOURCE = re.compile(
    r"VVIP \(vip 0\) vsource type=pwl \\\n\s*wave=\[[^\]]+\]",
    re.DOTALL,
)
_VCLK_SOURCE = re.compile(
    r"VCLK \(clk 0\) vsource type=pulse \\\n\s*val0=[^\n]+",
    re.DOTALL,
)


def _continuous_cfg(cfg: ComparatorConfig) -> ComparatorConfig:
    """Return a continuous-mode config for native kickback benches."""
    return replace(cfg, mode=ComparatorMode.CONTINUOUS)


def _hysteresis_render_cfg(cfg: ComparatorConfig) -> ComparatorConfig:
    """Return clocked-mode config for native hysteresis on stepwise PWL ramps.

    Clocked sampling at ``fs`` avoids continuous-mode chatter; stepwise vip PWL
    holds each sample constant over one clock period (matches Python grid).
    """
    return replace(cfg, mode=ComparatorMode.CLOCKED)


def spectre_needs_finalize(
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    *,
    netlist_stem: str,
) -> bool:
    """Return True when Spectre waveforms need Python decision replay.

    Hysteresis and kickback benches always use native Verilog-A ``v_out``.
    Trip and delay use native VA when continuous with no noise, hysteresis, or kickback.
    """
    if netlist_stem in {"kickback_step", "hysteresis_sweep"}:
        return False
    return _needs_python_finalize(cfg, imp, netlist_stem=netlist_stem)


def _resample_waveform_uniform(
    waveform: dict[str, NDArray[np.float64]],
    fs_hz: float,
    *,
    sample_offset_frac: float = 0.0,
) -> dict[str, NDArray[np.float64]]:
    """Resample exported SPICE columns onto a uniform ``1/fs`` grid."""
    if fs_hz <= 0.0 or len(waveform.get("time", [])) <= 1:
        return waveform
    time_src = waveform["time"]
    dt_nom = 1.0 / fs_hz
    t_end = float(time_src[-1])
    t_start = sample_offset_frac * dt_nom
    time_uniform = np.arange(t_start, t_end + dt_nom, dt_nom, dtype=np.float64)
    if sample_offset_frac > 0.0:
        time_uniform = np.minimum(time_uniform, t_end)
    else:
        time_uniform = time_uniform[time_uniform <= t_end + 1e-18]
    resampled: dict[str, NDArray[np.float64]] = {"time": time_uniform}
    for key in ("vip", "vin", "clk", "v_out", "v_diff"):
        if key in waveform:
            resampled[key] = np.interp(time_uniform, time_src, waveform[key])
    return resampled


def _stepwise_pwl_pairs(
    time: NDArray[np.float64],
    values: NDArray[np.float64],
) -> str:
    """Return stepwise PWL wave pairs holding ``values`` constant per interval.

    Each segment ``[time[i], time[i+1])`` stays at ``values[i]`` so clocked
    comparators sample the same vip as the Python discrete grid.
    """
    eps = 1e-15
    pairs: list[str] = []
    for idx, (t_val, v_val) in enumerate(zip(time, values)):
        pairs.append(f"{t_val:.12e} {v_val:.12e}")
        if idx + 1 < len(time):
            t_hold = float(time[idx + 1]) - eps
            if t_hold > t_val:
                pairs.append(f"{t_hold:.12e} {v_val:.12e}")
    return " ".join(pairs)


def _render_trip_vip_pwl_source(
    cfg: ComparatorConfig,
    sweep: BenchSweepConfig,
) -> str:
    """Render a multi-point PWL vip source matching ngspice/Python trip sweep."""
    vref = cfg.effective_vref_v()
    num_points = sweep.vip_points
    dt = 1.0 / cfg.fs_hz
    time = np.arange(num_points, dtype=np.float64) * dt
    vip = np.linspace(vref - sweep.vip_span_v, vref + sweep.vip_span_v, num_points)
    pairs = " ".join(f"{t:.12e} {v:.12e}" for t, v in zip(time, vip))
    return f"VVIP (vip 0) vsource type=pwl wave=[{pairs}]"


def _render_hysteresis_vip_pwl_source(
    cfg: ComparatorConfig,
    sweep: BenchSweepConfig,
) -> str:
    """Render stepwise up-then-down vip PWL matching ngspice/Python hysteresis."""
    vref = cfg.effective_vref_v()
    num_points = sweep.vip_points
    dt = 1.0 / cfg.fs_hz
    vip_up = np.linspace(vref - sweep.vip_span_v, vref + sweep.vip_span_v, num_points)
    vip_dn = vip_up[::-1]
    time_up = np.arange(num_points, dtype=np.float64) * dt
    time_dn = np.arange(num_points, 2 * num_points, dtype=np.float64) * dt
    time = np.concatenate([time_up, time_dn])
    vip = np.concatenate([vip_up, vip_dn])
    pairs = _stepwise_pwl_pairs(time, vip)
    return f"VVIP (vip 0) vsource type=pwl wave=[{pairs}]"


def _render_grid_sampled_clk_source(fs_hz: float) -> str:
    """Render a clock with delayed edges so PWL vip settles before each sample."""
    dt = 1.0 / fs_hz
    clk_delay = dt * 0.01
    return (
        "VCLK (clk 0) vsource type=pulse "
        f"val0=0 val1=1 delay={clk_delay:.12e} rise=100p fall=100p "
        f"width={0.5 * dt:.12e} period={dt:.12e}"
    )


def find_spectre_executable() -> str:
    """Return the Spectre binary path or raise ``SpectreNotFoundError``."""
    found = shutil.which("spectre")
    if found:
        return found
    for candidate in (
        "/eda/cadence/SPECTRE241/tools/bin/spectre",
        "/eda/cadence/SPECTRE231/tools/bin/spectre",
    ):
        if Path(candidate).is_file():
            return candidate
    raise SpectreNotFoundError(
        "Cadence Spectre not found on PATH. Install Spectre or use the Python engine."
    )


def _mode_id(cfg: ComparatorConfig) -> int:
    return {
        ComparatorMode.CONTINUOUS: 0,
        ComparatorMode.CLOCKED: 1,
        ComparatorMode.LATCHED: 2,
    }[cfg.mode]


def _port_style_id(cfg: ComparatorConfig) -> int:
    return 0 if cfg.port_style == PortStyle.DIFFERENTIAL else 1


def _spectre_parameter_value(name: str, value: float | int) -> str:
    if isinstance(value, int):
        return str(value)
    if value == 0.0:
        return "0.0"
    return f"{value:.12g}"


def _absolutize_spectre_includes(
    text: str,
    repo_root: Path,
    *,
    va_path: Path | None = None,
) -> str:
    """Replace repo-relative ``include`` with an absolute ``ahdl_include`` path."""
    resolved_va = (va_path or (repo_root / "veriloga/configurable_comparator.va")).resolve()
    return _COMPARATOR_INCLUDE.sub(f'ahdl_include "{resolved_va}"\n', text)


def _is_nutascii_continuation_line(line: str) -> bool:
    return line.startswith("\t")


def read_spectre_nutascii(path: Path) -> dict[str, NDArray[np.float64]]:
    """Read a Spectre nutascii transient raw file."""
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        values_idx = lines.index("Values:")
    except ValueError as exc:
        msg = f"No Values section found in Spectre raw file: {path}"
        raise ValueError(msg) from exc

    var_names = _parse_variable_names(lines[:values_idx])
    if not var_names:
        msg = f"No variables found in Spectre raw file: {path}"
        raise ValueError(msg)

    columns: dict[str, list[float]] = {name: [] for name in var_names}
    data_lines = lines[values_idx + 1 :]
    line_idx = 0
    while line_idx < len(data_lines):
        row = _split_numeric_row(data_lines[line_idx])
        line_idx += 1
        if len(row) < 2:
            continue
        values = row[1:]
        while (
            len(values) < len(var_names)
            and line_idx < len(data_lines)
            and _is_nutascii_continuation_line(data_lines[line_idx])
        ):
            values.extend(_split_numeric_row(data_lines[line_idx]))
            line_idx += 1
        if len(values) < len(var_names):
            msg = (
                f"Expected {len(var_names)} samples per point in {path}, got {len(values)}."
            )
            raise ValueError(msg)
        for name, value in zip(var_names, values[: len(var_names)]):
            columns[name].append(value)

    return {name: np.asarray(values, dtype=np.float64) for name, values in columns.items()}


def _parse_variable_names(header_lines: list[str]) -> list[str]:
    names: list[str] = []
    in_variables = False
    for line in header_lines:
        if line.startswith("Variables:"):
            in_variables = True
            names.extend(_variable_names_from_line(line))
            continue
        if not in_variables:
            continue
        if line.startswith("Values:"):
            break
        names.extend(_variable_names_from_line(line))
    return names


def _variable_names_from_line(line: str) -> list[str]:
    text = line.split("Variables:", 1)[-1]
    parts = [part.strip() for part in text.split("\t") if part.strip()]
    names: list[str] = []
    idx = 0
    while idx < len(parts):
        if parts[idx].isdigit() and idx + 1 < len(parts):
            names.append(parts[idx + 1])
            idx += 2
            while idx < len(parts) and not parts[idx].isdigit():
                idx += 1
        else:
            idx += 1
    return names


def _split_numeric_row(line: str) -> list[float]:
    tokens = [token for token in re.split(r"[\t ]+", line.strip()) if token]
    return [float(token) for token in tokens]


def render_spectre_netlist(
    template_path: Path,
    *,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    bench: BenchSweepConfig | None = None,
    vip_near_trip_v: float | None = None,
    repo_root: Path | None = None,
    va_path: Path | None = None,
) -> str:
    """Render a Spectre testbench with comparator settings."""
    sweep = bench or BenchSweepConfig()
    if template_path.stem == "kickback_step":
        render_cfg = _continuous_cfg(cfg)
    elif template_path.stem == "hysteresis_sweep":
        render_cfg = _hysteresis_render_cfg(cfg)
    else:
        render_cfg = cfg
    vref = render_cfg.effective_vref_v()
    overrides: dict[str, str] = {
        "mode": _spectre_parameter_value("mode", _mode_id(render_cfg)),
        "port_style": _spectre_parameter_value("port_style", _port_style_id(cfg)),
        "offset_v": _spectre_parameter_value("offset_v", imp.offset_v),
        "hysteresis_v": _spectre_parameter_value("hysteresis_v", imp.hysteresis_v),
        "vref_v": _spectre_parameter_value("vref_v", vref),
        "voh_v": _spectre_parameter_value("voh_v", cfg.voh_v),
        "vol_v": _spectre_parameter_value("vol_v", cfg.vol_v),
        "r_out_ohm": _spectre_parameter_value("r_out_ohm", imp.r_out_ohm),
        "c_load_f": _spectre_parameter_value("c_load_f", imp.c_load_f),
        "t_pd_min": _spectre_parameter_value("t_pd_min", imp.t_pd_min_s),
        "k_rc": _spectre_parameter_value("k_rc", imp.k_rc),
        "k_od": _spectre_parameter_value("k_od", imp.k_od),
        "v_od_min": _spectre_parameter_value("v_od_min", imp.v_od_min_v),
        "kickback_q": _spectre_parameter_value("kickback_q", imp.kickback_coulombs),
        "cin_p": _spectre_parameter_value("cin_p", imp.cin_p_f),
        "cin_n": _spectre_parameter_value("cin_n", imp.cin_n_f),
        "sigma_noise": _spectre_parameter_value("sigma_noise", imp.sigma_noise_v),
        "threshold_offset_v": _spectre_parameter_value(
            "threshold_offset_v",
            imp.threshold_offset_at(cfg.flash_index),
        ),
        "t_resolve_0": _spectre_parameter_value("t_resolve_0", imp.t_resolve_0_s),
        "k_meta": _spectre_parameter_value("k_meta", imp.k_meta),
        "v_meta": _spectre_parameter_value("v_meta", imp.v_meta_v),
        "noise_seed": _spectre_parameter_value("noise_seed", imp.noise_seed),
        "fs": _spectre_parameter_value("fs", cfg.fs_hz),
        "vip_span": _spectre_parameter_value("vip_span", sweep.vip_span_v),
        "vip_points": _spectre_parameter_value("vip_points", sweep.vip_points),
        "overdrive_v": _spectre_parameter_value("overdrive_v", sweep.overdrive_v),
        "num_periods": _spectre_parameter_value("num_periods", sweep.num_periods),
    }

    if template_path.stem == "trip_sweep":
        overrides["t_stop"] = _spectre_parameter_value(
            "t_stop",
            sweep.vip_points / cfg.fs_hz,
        )
    elif template_path.stem == "hysteresis_sweep":
        overrides["t_stop"] = _spectre_parameter_value(
            "t_stop",
            (2 * sweep.vip_points - 1) / cfg.fs_hz,
        )
        # Static hysteresis width uses instant v_out (matches Python simulate_hysteresis_sweep).
        overrides["t_pd_min"] = _spectre_parameter_value("t_pd_min", 0.0)
        overrides["k_rc"] = _spectre_parameter_value("k_rc", 0.0)
        overrides["k_od"] = _spectre_parameter_value("k_od", 0.0)
    elif template_path.stem == "kickback_step":
        if vip_near_trip_v is None:
            vip_hi = (
                vref
                + imp.offset_v
                + imp.threshold_offset_at(cfg.flash_index)
                + 1e-6
            )
        else:
            vip_hi = vip_near_trip_v
        vip_lo = vip_hi - 2e-6
        overrides["vip_hi"] = _spectre_parameter_value("vip_hi", vip_hi)
        overrides["vip_lo"] = _spectre_parameter_value("vip_lo", vip_lo)
        overrides["t_step"] = _spectre_parameter_value("t_step", 1.0 / cfg.fs_hz)
        overrides["t_stop"] = _spectre_parameter_value("t_stop", 4.0 / cfg.fs_hz)
    elif template_path.stem == "delay_step":
        overrides["t_stop"] = _spectre_parameter_value(
            "t_stop",
            sweep.num_periods / cfg.fs_hz,
        )
        overrides["t_step"] = _spectre_parameter_value("t_step", 1.0 / cfg.fs_hz)

    text = template_path.read_text(encoding="utf-8")

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in overrides:
            return f"parameters {name}={overrides[name]}"
        return match.group(0)

    text = _PARAMETER_LINE.sub(_replace, text)
    if template_path.stem == "trip_sweep":
        text = _TRIP_VVIP_SOURCE.sub(_render_trip_vip_pwl_source(cfg, sweep), text)
    elif template_path.stem == "hysteresis_sweep":
        text = _HYST_VVIP_SOURCE.sub(
            _render_hysteresis_vip_pwl_source(render_cfg, sweep),
            text,
        )
        text = _VCLK_SOURCE.sub(
            _render_grid_sampled_clk_source(render_cfg.fs_hz),
            text,
        )
    if repo_root is not None:
        text = _absolutize_spectre_includes(text, repo_root, va_path=va_path)
    return text


def cleanup_spectre_artifacts(directory: Path, netlist_stem: str) -> None:
    """Remove Spectre run debris under ``directory``."""
    for path in (directory / f"{netlist_stem}.ahdlSimDB", directory / "status"):
        if not path.exists():
            continue
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def run_spectre_testbench(
    *,
    repo_root: Path,
    scs_path: Path,
    output_csv: Path,
    log_path: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    bench: BenchSweepConfig | None = None,
    vip_near_trip_v: float | None = None,
    cleanup_ahdl_cache: bool = False,
) -> SpectreRunResult:
    """Run a Spectre testbench, export nutascii raw, and write analysis CSV."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    run_dir = log_path.parent.resolve()
    netlist_stem = scs_path.stem
    cleanup_spectre_artifacts(repo_root.resolve(), netlist_stem)

    rendered_dir = run_dir / "netlists"
    rendered_dir.mkdir(parents=True, exist_ok=True)
    va_dst = rendered_dir / "configurable_comparator.va"
    va_src = repo_root / "veriloga" / "configurable_comparator.va"
    va_dst.write_text(va_src.read_text(encoding="utf-8"), encoding="utf-8")

    run_scs_path = rendered_dir / scs_path.name
    run_scs_path.write_text(
        render_spectre_netlist(
            scs_path,
            cfg=cfg,
            imp=imp,
            bench=bench,
            vip_near_trip_v=vip_near_trip_v,
            repo_root=repo_root,
            va_path=va_dst.resolve(),
        ),
        encoding="utf-8",
    )

    raw_path = run_dir / f"{netlist_stem}.nutascii"
    executable = find_spectre_executable()
    cmd = [
        executable,
        str(run_scs_path.resolve()),
        "-format",
        "nutascii",
        "-raw",
        str(raw_path.resolve()),
    ]
    header = [
        f"# Spectre simulation log: {scs_path.name}",
        f"Generated: {datetime.now(tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"Spectre run directory: {run_dir}",
        f"Command: {' '.join(cmd)}",
        f"Raw output: {raw_path.resolve()}",
        "",
    ]
    with log_path.open("w", encoding="utf-8") as log_file:
        log_file.write("\n".join(header))
        log_file.flush()
        subprocess.run(
            cmd,
            check=True,
            cwd=run_dir,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )

    if cleanup_ahdl_cache:
        cleanup_spectre_artifacts(run_dir, netlist_stem)

    waveform = read_spectre_nutascii(raw_path)
    if "time" not in waveform and "TIME" in waveform:
        waveform["time"] = waveform.pop("TIME")
    waveform = _normalize_waveform_keys(waveform)
    stem = scs_path.stem
    if spectre_needs_finalize(cfg, imp, netlist_stem=stem):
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
        offset_frac = 0.5 if stem == "hysteresis_sweep" else 0.0
        waveform = _resample_waveform_uniform(
            waveform, resample_cfg.fs_hz, sample_offset_frac=offset_frac
        )
    write_waveform_csv(output_csv, waveform)
    return SpectreRunResult(
        netlist_path=run_scs_path.resolve(),
        raw_path=raw_path.resolve(),
        log_path=log_path.resolve(),
        csv_path=output_csv.resolve(),
    )


def _normalize_waveform_keys(
    waveform: dict[str, NDArray[np.float64]],
) -> dict[str, NDArray[np.float64]]:
    """Map Spectre probe names to shared CSV column names."""
    mapping = {
        "vip": "vip",
        "vin": "vin",
        "clk": "clk",
        "v_out": "v_out",
        "time": "time",
    }
    result: dict[str, NDArray[np.float64]] = {}
    for key, values in waveform.items():
        lower = key.lower()
        if lower in mapping:
            result[mapping[lower]] = values
    if "time" not in result:
        for key, values in waveform.items():
            if key.lower() == "time":
                result["time"] = values
                break
    return result


def run_trip_sweep_testbench(
    *,
    output_dir: Path,
    cfg: ComparatorConfig,
    imp: ComparatorImpairmentConfig,
    bench: BenchSweepConfig | None = None,
    log_path: Path | None = None,
) -> dict[str, NDArray[np.float64]]:
    """Run the Spectre trip sweep and return waveform data."""
    repo = package_root()
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_spectre_testbench(
        repo_root=repo,
        scs_path=repo / "testbench" / "spectre" / "trip_sweep.scs",
        output_csv=output_dir / "trip_waveform.csv",
        log_path=log_path or logs_dir / "spectre_trip_sweep.log",
        cfg=cfg,
        imp=imp,
        bench=bench,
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
    """Run the Spectre delay step bench and return waveform data."""
    repo = package_root()
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_spectre_testbench(
        repo_root=repo,
        scs_path=repo / "testbench" / "spectre" / "delay_step.scs",
        output_csv=output_dir / "delay_waveform.csv",
        log_path=log_path or logs_dir / "spectre_delay_step.log",
        cfg=cfg,
        imp=imp,
        bench=bench,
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
    """Run the Spectre hysteresis sweep and return waveform data."""
    repo = package_root()
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_spectre_testbench(
        repo_root=repo,
        scs_path=repo / "testbench" / "spectre" / "hysteresis_sweep.scs",
        output_csv=output_dir / "hysteresis_waveform.csv",
        log_path=log_path or logs_dir / "spectre_hysteresis_sweep.log",
        cfg=cfg,
        imp=imp,
        bench=bench,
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
    """Run the Spectre kickback toggle bench and return waveform data."""
    repo = package_root()
    logs_dir = output_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    result = run_spectre_testbench(
        repo_root=repo,
        scs_path=repo / "testbench" / "spectre" / "kickback_step.scs",
        output_csv=output_dir / "kickback_waveform.csv",
        log_path=log_path or logs_dir / "spectre_kickback_step.log",
        cfg=cfg,
        imp=imp,
        vip_near_trip_v=vip_near_trip_v,
    )
    return read_waveform_csv(result.csv_path)


def default_template_dir() -> Path:
    """Return the repository ``testbench/spectre`` directory."""
    return package_root() / "testbench" / "spectre"

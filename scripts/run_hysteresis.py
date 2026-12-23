#!/usr/bin/env python3
"""Run comparator hysteresis up/down sweep and plot results."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
from typing import Any

import numpy as np

from comparator_model.cli_helpers import (
    add_comparator_args,
    add_impairment_args,
    add_output_args,
    add_simulator_args,
    add_sweep_args,
    build_comparator_config,
    build_impairment_config,
    build_sweep_config,
    resolve_engine_label,
)
from comparator_model.io import write_waveform_csv
from comparator_model.ngspice_engine import (
    NgspiceNotFoundError,
    run_hysteresis_sweep_testbench,
)
from comparator_model.report import write_metrics_json
from comparator_model.spectre_engine import (
    SpectreNotFoundError,
    run_hysteresis_sweep_testbench as run_spectre_hysteresis,
)
from comparator_model.static import (
    hysteresis_from_concatenated_waveform,
    plot_hysteresis,
    simulate_hysteresis_sweep,
)

METRICS_FILENAME = "comparator_metrics.json"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    add_comparator_args(parser)
    add_impairment_args(parser)
    add_simulator_args(parser)
    add_sweep_args(parser)
    add_output_args(parser)
    return parser.parse_args()


def _merge_metrics(path: Path, section: str, payload: dict[str, Any]) -> None:
    existing: dict[str, Any] = {}
    if path.is_file():
        existing = json.loads(path.read_text(encoding="utf-8"))
    existing[section] = payload
    write_metrics_json(path, existing)


def _resample_waveform(
    data: dict[str, np.ndarray],
    fs_hz: float,
) -> dict[str, np.ndarray]:
    """Resample exported SPICE data onto a uniform ``1/fs`` grid."""
    time = data.get("time_s", data["time"])
    if fs_hz <= 0.0 or len(time) <= 1:
        return data
    dt_nom = 1.0 / fs_hz
    t_end = float(time[-1])
    time_uniform = np.arange(0.0, t_end + 0.5 * dt_nom, dt_nom, dtype=np.float64)
    resampled: dict[str, np.ndarray] = {"time": time_uniform}
    for key in ("vip", "vin", "clk", "v_out"):
        if key in data:
            resampled[key] = np.interp(time_uniform, time, data[key])
    return resampled


def main() -> int:
    args = _parse_args()
    cfg = build_comparator_config(args)
    imp = build_impairment_config(args)
    bench = build_sweep_config(args)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        if args.simulator == "python":
            waveform = simulate_hysteresis_sweep(
                cfg,
                imp,
                vip_span_v=bench.vip_span_v,
                num_points=bench.vip_points,
            )
            write_waveform_csv(
                output_dir / "hysteresis_waveform.csv",
                {
                    "time": np.concatenate(
                        [
                            np.arange(bench.vip_points) / cfg.fs_hz,
                            np.arange(bench.vip_points, 2 * bench.vip_points) / cfg.fs_hz,
                        ]
                    ),
                    "vip": np.concatenate([waveform["vip_v"], waveform["vip_v"][::-1]]),
                    "v_out": np.concatenate([waveform["v_out_up_v"], waveform["v_out_dn_v"]]),
                },
            )
        elif args.simulator == "ngspice":
            raw = run_hysteresis_sweep_testbench(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
            raw = _resample_waveform(raw, cfg.fs_hz)
            waveform = hysteresis_from_concatenated_waveform(
                raw["vip"],
                raw["v_out"],
                cfg,
                num_points=bench.vip_points,
            )
            write_waveform_csv(
                output_dir / "hysteresis_waveform.csv",
                {
                    "time": np.concatenate(
                        [
                            np.arange(bench.vip_points) / cfg.fs_hz,
                            np.arange(bench.vip_points, 2 * bench.vip_points) / cfg.fs_hz,
                        ]
                    ),
                    "vip": np.concatenate([waveform["vip_v"], waveform["vip_v"][::-1]]),
                    "v_out": np.concatenate([waveform["v_out_up_v"], waveform["v_out_dn_v"]]),
                },
            )
        elif args.simulator == "spectre":
            raw = run_spectre_hysteresis(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
            waveform = hysteresis_from_concatenated_waveform(
                raw["vip"],
                raw["v_out"],
                cfg,
                num_points=bench.vip_points,
            )
        else:
            raise ValueError(f"Unknown simulator: {args.simulator}")
    except (NgspiceNotFoundError, SpectreNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    plot_hysteresis(waveform, output_dir / "hysteresis_sweep.svg")

    hyst_payload = {
        "v_trip_up_v": waveform["v_trip_up_v"],
        "v_trip_dn_v": waveform["v_trip_dn_v"],
        "hysteresis_measured_v": waveform["hysteresis_measured_v"],
        "hysteresis_config_v": imp.hysteresis_v,
        "engine": args.simulator,
        "port_style": cfg.port_style.value,
        "use_case": cfg.use_case.value,
    }
    write_metrics_json(output_dir / "hysteresis_metrics.json", hyst_payload)
    _merge_metrics(output_dir / METRICS_FILENAME, "hysteresis", hyst_payload)

    engine = resolve_engine_label(args.simulator)
    print(
        f"Hysteresis width = {waveform['hysteresis_measured_v'] * 1e3:.4f} mV "
        f"(configured {imp.hysteresis_v * 1e3:.4f} mV, {engine})"
    )
    print(f"Wrote {output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

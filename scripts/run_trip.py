#!/usr/bin/env python3
"""Run comparator trip / offset sweep and plot results."""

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
from comparator_model.ngspice_engine import NgspiceNotFoundError, run_trip_sweep_testbench
from comparator_model.report import write_metrics_json
from comparator_model.spectre_engine import SpectreNotFoundError, run_trip_sweep_testbench as run_spectre_trip
from comparator_model.static import (
    TripWaveform,
    compute_trip_metrics,
    plot_trip_sweep,
    simulate_trip_sweep,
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


def _csv_to_trip_waveform(data: dict[str, np.ndarray]) -> TripWaveform:
    """Map shared CSV columns to :class:`TripWaveform` keys."""
    vip = data.get("vip_v", data["vip"])
    v_out = data.get("v_out_v", data["v_out"])
    time_s = data.get("time_s", data["time"])
    clk = data.get("clk", np.zeros_like(vip))
    v_diff = data.get("v_diff_v", data.get("v_diff", np.zeros_like(vip)))
    return TripWaveform(
        vip_v=vip,
        v_out_v=v_out,
        v_diff_v=v_diff,
        time_s=time_s,
        clk=clk,
    )


def _merge_metrics(path: Path, section: str, payload: dict[str, Any]) -> None:
    """Merge a bench section into ``comparator_metrics.json``."""
    existing: dict[str, Any] = {}
    if path.is_file():
        existing = json.loads(path.read_text(encoding="utf-8"))
    existing[section] = payload
    write_metrics_json(path, existing)


def main() -> int:
    args = _parse_args()
    cfg = build_comparator_config(args)
    imp = build_impairment_config(args)
    bench = build_sweep_config(args)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        if args.simulator == "python":
            waveform = simulate_trip_sweep(
                cfg,
                imp,
                vip_span_v=bench.vip_span_v,
                num_points=bench.vip_points,
            )
            write_waveform_csv(
                output_dir / "trip_waveform.csv",
                {
                    "time": waveform["time_s"],
                    "vip": waveform["vip_v"],
                    "vin": np.full_like(waveform["vip_v"], cfg.vref_v),
                    "clk": waveform["clk"],
                    "v_out": waveform["v_out_v"],
                    "v_diff": waveform["v_diff_v"],
                },
            )
        elif args.simulator == "ngspice":
            raw = run_trip_sweep_testbench(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
            waveform = _csv_to_trip_waveform(raw)
        elif args.simulator == "spectre":
            raw = run_spectre_trip(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
            waveform = _csv_to_trip_waveform(raw)
        else:
            raise ValueError(f"Unknown simulator: {args.simulator}")
    except (NgspiceNotFoundError, SpectreNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    metrics = compute_trip_metrics(waveform, cfg)
    plot_trip_sweep(
        waveform,
        cfg,
        output_dir / "trip_sweep.svg",
        metrics=metrics,
    )

    trip_payload = {
        "v_trip_v": metrics.v_trip_v,
        "v_ref_expected_v": metrics.v_ref_expected_v,
        "offset_error_v": metrics.offset_error_v,
        "offset_error_lsb": metrics.offset_error_lsb,
        "engine": args.simulator,
        "port_style": cfg.port_style.value,
        "use_case": cfg.use_case.value,
    }
    write_metrics_json(output_dir / "trip_metrics.json", trip_payload)
    _merge_metrics(output_dir / METRICS_FILENAME, "trip", trip_payload)

    engine = resolve_engine_label(args.simulator)
    print(f"Trip offset error = {metrics.offset_error_v * 1e3:.4f} mV ({engine})")
    print(f"Wrote {output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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
from comparator_model.report import write_metrics_json
from comparator_model.static import plot_hysteresis, simulate_hysteresis_sweep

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


def main() -> int:
    args = _parse_args()
    cfg = build_comparator_config(args)
    imp = build_impairment_config(args)
    bench = build_sweep_config(args)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.simulator != "python":
        print(
            f"warning: hysteresis bench uses Python macromodel ({args.simulator} engine not wired)",
            file=sys.stderr,
        )

    waveform = simulate_hysteresis_sweep(
        cfg,
        imp,
        vip_span_v=bench.vip_span_v,
        num_points=bench.vip_points,
    )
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

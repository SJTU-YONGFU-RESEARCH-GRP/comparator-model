#!/usr/bin/env python3
"""Run trip, hysteresis, delay, and kickback benches; write combined REPORT.md."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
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
    resolve_engine_label,
)
from comparator_model.report import write_summary_md

SCRIPT_DIR = Path(__file__).resolve().parent
REPORT_FILENAME = "REPORT.md"
METRICS_FILENAME = "comparator_metrics.json"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    add_comparator_args(parser)
    add_impairment_args(parser)
    add_simulator_args(parser)
    add_sweep_args(parser)
    add_output_args(parser)
    parser.add_argument(
        "--sweep-cload",
        action="store_true",
        help="Include C_load sweep in the delay bench.",
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Only assemble REPORT.md from existing metrics (skip bench scripts).",
    )
    return parser.parse_args()


def _run_script(name: str, output_dir: Path, extra: list[str]) -> None:
    cmd = [sys.executable, str(SCRIPT_DIR / name), "--output-dir", str(output_dir), *extra]
    env = os.environ.copy()
    src = _ROOT / "src"
    if src.is_dir():
        env["PYTHONPATH"] = f"{src}{os.pathsep}{env.get('PYTHONPATH', '')}".rstrip(os.pathsep)
    subprocess.run(cmd, check=True, env=env)


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    args = _parse_args()
    cfg = build_comparator_config(args)
    imp = build_impairment_config(args)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    common = [
        "--simulator",
        args.simulator,
        "--mode",
        cfg.mode.value,
        "--port-style",
        cfg.port_style.value,
        "--use-case",
        cfg.use_case.value,
        "--vref-v",
        str(cfg.vref_v),
        "--fs",
        str(cfg.fs_hz),
        "--c-load-f",
        str(imp.c_load_f),
    ]
    if args.ideal:
        common.append("--ideal")
    else:
        common.extend(
            [
                "--offset-v",
                str(imp.offset_v),
                "--hysteresis-v",
                str(imp.hysteresis_v),
                "--kickback-coulombs",
                str(imp.kickback_coulombs),
            ]
        )

    if not args.report_only:
        delay_extra = ["--sweep-cload"] if args.sweep_cload else []
        _run_script("run_trip.py", output_dir, common)
        _run_script("run_hysteresis.py", output_dir, common)
        _run_script("run_delay.py", output_dir, common + delay_extra)
        _run_script("run_kickback.py", output_dir, common)

    combined = _load_json(output_dir / METRICS_FILENAME)
    if not combined:
        print(f"No metrics found at {output_dir / METRICS_FILENAME}", file=sys.stderr)
        return 1
    figures: list[tuple[str, str]] = []
    for rel, caption in (
        ("trip_sweep.svg", "Trip / offset sweep"),
        ("hysteresis_sweep.svg", "Hysteresis sweep"),
        ("delay_bench.svg", "Propagation delay"),
        ("delay_vs_cload.svg", "t_pd vs C_load"),
    ):
        if (output_dir / rel).is_file():
            figures.append((rel, caption))

    write_summary_md(
        output_dir / REPORT_FILENAME,
        metrics=combined,
        engine=args.simulator,
        figures=tuple(figures),
    )

    engine = resolve_engine_label(args.simulator)
    trip = combined.get("trip", {})
    delay = combined.get("delay", {})
    hyst = combined.get("hysteresis", {})
    print(f"Analysis complete ({engine})")
    if trip:
        print(f"  Trip offset error: {trip.get('offset_error_v', 0.0) * 1e3:.4f} mV")
    if hyst:
        print(f"  Hysteresis width: {hyst.get('hysteresis_measured_v', 0.0) * 1e3:.4f} mV")
    if delay:
        print(f"  t_pd: {delay.get('t_pd_measured_s', 0.0) * 1e12:.2f} ps")
    print(f"Wrote {output_dir / REPORT_FILENAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

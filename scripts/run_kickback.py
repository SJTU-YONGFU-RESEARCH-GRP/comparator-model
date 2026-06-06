#!/usr/bin/env python3
"""Run comparator kickback impulse bench near the trip point."""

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
    build_comparator_config,
    build_impairment_config,
    resolve_engine_label,
)
from comparator_model.kickback import kickback_from_waveform, simulate_kickback
from comparator_model.ngspice_engine import NgspiceNotFoundError, run_kickback_step_testbench
from comparator_model.report import write_metrics_json
from comparator_model.spectre_engine import (
    SpectreNotFoundError,
    run_kickback_step_testbench as run_spectre_kickback,
)

METRICS_FILENAME = "comparator_metrics.json"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    add_comparator_args(parser)
    add_impairment_args(parser)
    add_simulator_args(parser)
    add_output_args(parser)
    parser.add_argument(
        "--vip-near-trip-v",
        type=float,
        default=None,
        help="vip slightly above trip (V); auto when omitted.",
    )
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
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        if args.simulator == "python":
            result = simulate_kickback(
                cfg,
                imp,
                vip_near_trip_v=args.vip_near_trip_v,
            )
        elif args.simulator == "ngspice":
            raw = run_kickback_step_testbench(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                vip_near_trip_v=args.vip_near_trip_v,
            )
            result = kickback_from_waveform(
                raw["time"],
                raw["vip"],
                raw["vin"],
                raw["v_out"],
                cfg,
                imp,
            )
        elif args.simulator == "spectre":
            raw = run_spectre_kickback(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                vip_near_trip_v=args.vip_near_trip_v,
            )
            result = kickback_from_waveform(
                raw["time"],
                raw["vip"],
                raw["vin"],
                raw["v_out"],
                cfg,
                imp,
            )
        else:
            raise ValueError(f"Unknown simulator: {args.simulator}")
    except (NgspiceNotFoundError, SpectreNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    kickback_payload = {
        "delta_vip_v": result["delta_vip_v"],
        "delta_vin_v": result["delta_vin_v"],
        "v_diff_before_v": result["v_diff_before_v"],
        "decision": result["decision"],
        "prev_decision": result["prev_decision"],
        "kickback_coulombs": imp.kickback_coulombs,
        "engine": args.simulator,
        "port_style": cfg.port_style.value,
        "use_case": cfg.use_case.value,
    }
    write_metrics_json(output_dir / "kickback_metrics.json", kickback_payload)
    _merge_metrics(output_dir / METRICS_FILENAME, "kickback", kickback_payload)

    engine = resolve_engine_label(args.simulator)
    print(
        f"Kickback Δvip = {result['delta_vip_v'] * 1e3:.4f} mV, "
        f"Δvin = {result['delta_vin_v'] * 1e3:.4f} mV ({engine})"
    )
    print(f"Wrote {output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

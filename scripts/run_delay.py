#!/usr/bin/env python3
"""Run comparator propagation-delay bench with optional C_load sweep."""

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
from comparator_model.config import BenchSweepConfig, ComparatorImpairmentConfig
from comparator_model.model import propagation_delay_s
from comparator_model.dynamic import (
    DelayWaveform,
    plot_delay,
    plot_delay_vs_cload,
    simulate_delay,
    simulate_delay_vs_cload,
)
from comparator_model.io import write_waveform_csv
from comparator_model.ngspice_engine import NgspiceNotFoundError, run_delay_step_testbench
from comparator_model.report import write_metrics_json
from comparator_model.spectre_engine import SpectreNotFoundError, run_delay_step_testbench as run_spectre_delay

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
        help="Also sweep C_load and write delay_vs_cload.svg.",
    )
    parser.add_argument(
        "--c-load-values",
        nargs="+",
        type=float,
        default=None,
        help="C_load sweep values (F); default uses BenchSweepConfig preset.",
    )
    return parser.parse_args()


def _merge_metrics(path: Path, section: str, payload: dict[str, Any]) -> None:
    existing: dict[str, Any] = {}
    if path.is_file():
        existing = json.loads(path.read_text(encoding="utf-8"))
    existing[section] = payload
    write_metrics_json(path, existing)


def _csv_to_delay_waveform(
    data: dict[str, np.ndarray],
    cfg,
    imp: ComparatorImpairmentConfig,
    *,
    overdrive_v: float,
) -> DelayWaveform:
    """Build a :class:`DelayWaveform` from engine CSV columns."""
    time_s = data.get("time_s", data["time"])
    vip = data.get("vip_v", data["vip"])
    v_out = data.get("v_out_v", data["v_out"])
    clk = data.get("clk", np.zeros_like(time_s))

    v_threshold = 0.5 * (cfg.voh_v + cfg.vol_v)
    vref = cfg.effective_vref_v(cfg.flash_index)
    step_time_s = 1.0 / cfg.fs_hz
    step_candidates = np.where(vip >= vref + 0.5 * overdrive_v)[0]
    if len(step_candidates) > 0:
        step_idx = int(step_candidates[0])
    else:
        step_idx = int(np.searchsorted(time_s, step_time_s, side="left"))
        step_idx = min(step_idx, len(time_s) - 1)
    edge_mask = (clk[1:] > 0.5) & (clk[:-1] <= 0.5)
    edge_idx = np.where(edge_mask)[0] + 1
    edges_after = edge_idx[edge_idx >= step_idx]
    sample_edge = int(edges_after[0]) if len(edges_after) > 0 else step_idx

    cross_idx = np.where((v_out[1:] >= v_threshold) & (v_out[:-1] < v_threshold))[0]
    cross_after = cross_idx[cross_idx >= sample_edge]
    if len(cross_after) > 0:
        t_cross = float(time_s[int(cross_after[0]) + 1])
        t_pd_measured = t_cross - float(time_s[sample_edge])
    else:
        t_pd_measured = 0.0

    t_pd_model = propagation_delay_s(overdrive_v, imp)

    return DelayWaveform(
        time_s=time_s,
        vip_v=vip,
        v_out_v=v_out,
        clk=clk,
        t_pd_measured_s=t_pd_measured,
        t_pd_model_s=t_pd_model,
    )


def main() -> int:
    args = _parse_args()
    cfg = build_comparator_config(args)
    imp = build_impairment_config(args)
    bench = build_sweep_config(args)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        if args.simulator == "python":
            waveform = simulate_delay(
                cfg,
                imp,
                overdrive_v=bench.overdrive_v,
                num_periods=bench.num_periods,
            )
            write_waveform_csv(
                output_dir / "delay_waveform.csv",
                {
                    "time": waveform["time_s"],
                    "vip": waveform["vip_v"],
                    "vin": np.full_like(waveform["vip_v"], cfg.vref_v),
                    "clk": waveform["clk"],
                    "v_out": waveform["v_out_v"],
                },
            )
        elif args.simulator == "ngspice":
            raw = run_delay_step_testbench(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
            waveform = _csv_to_delay_waveform(
                raw, cfg, imp, overdrive_v=bench.overdrive_v
            )
        elif args.simulator == "spectre":
            raw = run_spectre_delay(
                output_dir=output_dir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
            waveform = _csv_to_delay_waveform(
                raw, cfg, imp, overdrive_v=bench.overdrive_v
            )
        else:
            raise ValueError(f"Unknown simulator: {args.simulator}")
    except (NgspiceNotFoundError, SpectreNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    plot_delay(waveform, output_dir / "delay_bench.svg")

    delay_payload: dict[str, Any] = {
        "t_pd_measured_s": waveform["t_pd_measured_s"],
        "t_pd_model_s": waveform["t_pd_model_s"],
        "overdrive_v": bench.overdrive_v,
        "c_load_f": imp.c_load_f,
        "engine": args.simulator,
        "port_style": cfg.port_style.value,
        "use_case": cfg.use_case.value,
    }

    if args.sweep_cload:
        preset = BenchSweepConfig()
        c_values = args.c_load_values if args.c_load_values is not None else list(preset.c_load_values_f)
        cload_table = simulate_delay_vs_cload(cfg, imp, c_values, bench.overdrive_v)
        plot_delay_vs_cload(cload_table, output_dir / "delay_vs_cload.svg")
        delay_payload["c_load_sweep"] = [
            {"c_load_f": row.c_load_f, "t_pd_model_s": row.t_pd_model_s, "tau_out_s": row.tau_out_s}
            for row in cload_table.rows
        ]

    write_metrics_json(output_dir / "delay_metrics.json", delay_payload)
    _merge_metrics(output_dir / METRICS_FILENAME, "delay", delay_payload)

    engine = resolve_engine_label(args.simulator)
    print(
        f"t_pd = {waveform['t_pd_measured_s'] * 1e12:.2f} ps "
        f"(C_load = {imp.c_load_f * 1e15:.1f} fF, {engine})"
    )
    print(f"Wrote {output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Shared CLI helpers for comparator-model testbench scripts."""

from __future__ import annotations

import argparse

from comparator_model.config import (
    BenchSweepConfig,
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
    PortStyle,
    UseCase,
)


def add_comparator_args(parser: argparse.ArgumentParser) -> None:
    """Register core comparator configuration arguments."""
    parser.add_argument(
        "--mode",
        type=str,
        default="clocked",
        choices=[m.value for m in ComparatorMode],
        help="Comparator mode (continuous, clocked, latched).",
    )
    parser.add_argument(
        "--port-style",
        type=str,
        default="single_ended",
        choices=[p.value for p in PortStyle],
        help="Input port style (single_ended, differential).",
    )
    parser.add_argument(
        "--use-case",
        type=str,
        default="generic",
        choices=[u.value for u in UseCase],
        help="Application context (generic, sar, flash).",
    )
    parser.add_argument("--vref-v", type=float, default=0.5, help="Reference voltage (V).")
    parser.add_argument("--voh-v", type=float, default=1.0, help="Output high level (V).")
    parser.add_argument("--vol-v", type=float, default=0.0, help="Output low level (V).")
    parser.add_argument("--fs", type=float, default=1.0e6, dest="fs_hz", help="Clock rate (Hz).")
    parser.add_argument("--bits", type=int, default=10, help="Flash resolution (bits).")
    parser.add_argument(
        "--flash-index",
        type=int,
        default=0,
        help="Flash comparator index (0 .. 2**bits - 2).",
    )


def add_impairment_args(parser: argparse.ArgumentParser) -> None:
    """Register impairment / macromodel arguments."""
    parser.add_argument(
        "--ideal",
        action="store_true",
        help="Disable all impairments (ideal comparator).",
    )
    parser.add_argument("--offset-v", type=float, default=0.0, help="Input offset (V).")
    parser.add_argument("--hysteresis-v", type=float, default=0.0, help="Hysteresis width (V).")
    parser.add_argument(
        "--sigma-noise-v",
        type=float,
        default=0.0,
        help="Input-referred noise RMS (V).",
    )
    parser.add_argument("--r-out-ohm", type=float, default=500.0, help="Output resistance (Ω).")
    parser.add_argument(
        "--c-load-f",
        type=float,
        default=100e-15,
        help="Output load capacitance (F); affects t_pd.",
    )
    parser.add_argument("--t-pd-min-s", type=float, default=50e-12, help="Minimum t_pd (s).")
    parser.add_argument("--k-rc", type=float, default=1.0, help="RC delay scale factor.")
    parser.add_argument("--k-od", type=float, default=1e-9, help="Overdrive delay coefficient (V·s).")
    parser.add_argument("--v-od-min-v", type=float, default=1e-6, help="Overdrive floor (V).")
    parser.add_argument(
        "--t-resolve-0-s",
        type=float,
        default=100e-12,
        help="Base resolve time for latched mode (s).",
    )
    parser.add_argument("--k-meta", type=float, default=1.0, help="Metastability scale factor.")
    parser.add_argument("--v-meta-v", type=float, default=1e-3, help="Metastability voltage (V).")
    parser.add_argument(
        "--kickback-coulombs",
        type=float,
        default=0.0,
        help="Kickback charge per edge (C).",
    )
    parser.add_argument("--cin-p-f", type=float, default=100e-15, help="Positive input cap (F).")
    parser.add_argument("--cin-n-f", type=float, default=100e-15, help="Negative input cap (F).")
    parser.add_argument(
        "--threshold-offset-v",
        type=float,
        default=0.0,
        help="Scalar threshold offset (V).",
    )
    parser.add_argument("--noise-seed", type=int, default=1, help="RNG seed for input noise.")


def add_simulator_args(parser: argparse.ArgumentParser) -> None:
    """Register mutually exclusive simulator selection arguments."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--simulator",
        choices=("python", "ngspice", "spectre"),
        default="python",
        help="Simulation engine (default: python).",
    )
    group.add_argument(
        "--spectre",
        action="store_const",
        const="spectre",
        dest="simulator",
        help="Use Cadence Spectre (alias for --simulator spectre).",
    )
    group.add_argument(
        "--ngspice",
        action="store_const",
        const="ngspice",
        dest="simulator",
        help="Use ngspice behavioral netlists (alias for --simulator ngspice).",
    )


def add_sweep_args(parser: argparse.ArgumentParser) -> None:
    """Register bench sweep arguments."""
    parser.add_argument("--vip-span-v", type=float, default=0.2, help="Trip sweep half-span (V).")
    parser.add_argument("--num-points", type=int, default=500, help="Sweep sample count.")
    parser.add_argument("--overdrive-v", type=float, default=10e-3, help="Delay step overdrive (V).")
    parser.add_argument("--num-periods", type=int, default=5, help="Clock periods in delay bench.")


def add_output_args(parser: argparse.ArgumentParser) -> None:
    """Register output directory argument."""
    parser.add_argument(
        "--output-dir",
        type=str,
        default="outputs/python",
        help="Directory for CSV, SVG, and metrics JSON.",
    )


def resolve_engine_label(simulator: str) -> str:
    """Return a human-readable simulator label."""
    labels = {
        "python": "Python behavioral model",
        "spectre": "Cadence Spectre Verilog-A",
        "ngspice": "ngspice behavioral netlist",
    }
    return labels.get(simulator, simulator)


def build_comparator_config(args: argparse.Namespace) -> ComparatorConfig:
    """Build ``ComparatorConfig`` from parsed CLI arguments."""
    return ComparatorConfig(
        mode=ComparatorMode(args.mode),
        port_style=PortStyle(args.port_style),
        use_case=UseCase(args.use_case),
        vref_v=args.vref_v,
        voh_v=args.voh_v,
        vol_v=args.vol_v,
        fs_hz=args.fs_hz,
        bits=args.bits,
        flash_index=args.flash_index,
    )


def build_impairment_config(args: argparse.Namespace) -> ComparatorImpairmentConfig:
    """Build ``ComparatorImpairmentConfig`` from parsed CLI arguments."""
    if args.ideal:
        return ComparatorImpairmentConfig()
    return ComparatorImpairmentConfig(
        offset_v=args.offset_v,
        hysteresis_v=args.hysteresis_v,
        sigma_noise_v=args.sigma_noise_v,
        r_out_ohm=args.r_out_ohm,
        c_load_f=args.c_load_f,
        t_pd_min_s=args.t_pd_min_s,
        k_rc=args.k_rc,
        k_od=args.k_od,
        v_od_min_v=args.v_od_min_v,
        t_resolve_0_s=args.t_resolve_0_s,
        k_meta=args.k_meta,
        v_meta_v=args.v_meta_v,
        kickback_coulombs=args.kickback_coulombs,
        cin_p_f=args.cin_p_f,
        cin_n_f=args.cin_n_f,
        threshold_offset_v=args.threshold_offset_v,
        noise_seed=args.noise_seed,
    )


def build_sweep_config(args: argparse.Namespace) -> BenchSweepConfig:
    """Build ``BenchSweepConfig`` from parsed CLI arguments."""
    return BenchSweepConfig(
        vip_span_v=args.vip_span_v,
        vip_points=args.num_points,
        overdrive_v=args.overdrive_v,
        num_periods=args.num_periods,
    )

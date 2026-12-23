#!/usr/bin/env python3
"""Generate 3-engine (Python / ngspice / Spectre) SVG overlay plots for comparator-model."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from comparator_model.config import BenchSweepConfig, ComparatorConfig, ComparatorImpairmentConfig
from comparator_model.dynamic import simulate_delay_vs_cload
from comparator_model.ngspice_engine import run_delay_step_testbench as run_ngspice_delay
from comparator_model.spectre_engine import run_delay_step_testbench as run_spectre_delay

COLORS = ("#0033cc", "#cc0000", "#7f3fbf")
LABELS = ("python", "ngspice", "spectre")
STYLES = ("-", "--", ":")
LWS = (3.5, 2.8, 2.5)


def _apply_style(ax: plt.Axes) -> None:
    ax.grid(alpha=0.35, lw=1.1)
    ax.tick_params(axis="both", labelsize=10)
    for sp in ax.spines.values():
        sp.set_linewidth(2.0)


def _new_fig() -> tuple[plt.Figure, plt.Axes]:
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Liberation Sans", "Arial"]
    plt.rcParams["font.weight"] = "bold"
    plt.rcParams["axes.labelweight"] = "bold"
    plt.rcParams["axes.titleweight"] = "bold"
    return plt.subplots(figsize=(11, 5.0))


def _load_csv(path: Path) -> dict[str, np.ndarray]:
    if not path.is_file():
        return {}
    cols: dict[str, list[float]] = {}
    with path.open(newline="", encoding="utf-8") as fp:
        r = csv.DictReader(fp)
        for row in r:
            for k, v in row.items():
                if k is None or v is None:
                    continue
                cols.setdefault(k.strip().lower(), []).append(float(v))
    return {k: np.asarray(v, dtype=float) for k, v in cols.items()}


def _plot_trip(root: Path, out_dir: Path) -> None:
    fig, ax = _new_fig()
    plotted = False
    for idx, eng in enumerate(LABELS):
        data = _load_csv(root / eng / "trip_waveform.csv")
        x_key = "vip" if "vip" in data else "vip_v"
        y_key = "v_out" if "v_out" in data else "v_out_v"
        if x_key in data and y_key in data:
            ax.plot(
                data[x_key] * 1e3,
                data[y_key],
                STYLES[idx],
                color=COLORS[idx],
                lw=LWS[idx],
                label=eng,
            )
            plotted = True
    if not plotted:
        plt.close(fig)
        return
    ax.set_xlim(490.0, 520.0)
    ax.set_xlabel("Input Voltage vip (mV)", fontsize=13)
    ax.set_ylabel("Output Voltage v_out (V)", fontsize=13)
    ax.set_title("Comparator Trip Sweep (Python / ngspice / Spectre)", fontsize=17)
    _apply_style(ax)
    ax.legend(loc="best", fontsize=10)
    fig.tight_layout()
    fig.savefig(out_dir / "trip_sweep.svg", format="svg")
    plt.close(fig)


def _plot_delay(root: Path, out_dir: Path) -> None:
    fig, ax = _new_fig()
    plotted = False
    for idx, eng in enumerate(LABELS):
        data = _load_csv(root / eng / "delay_waveform.csv")
        t_key = "time" if "time" in data else "time_s"
        y_key = "v_out" if "v_out" in data else "v_out_v"
        if t_key in data and y_key in data:
            ax.plot(
                data[t_key] * 1e6,
                data[y_key],
                STYLES[idx],
                color=COLORS[idx],
                lw=LWS[idx],
                label=eng,
            )
            plotted = True
    if not plotted:
        plt.close(fig)
        return
    ax.set_xlabel("Time (µs)", fontsize=13)
    ax.set_ylabel("Output Voltage v_out (V)", fontsize=13)
    ax.set_title("Comparator Delay Step Response (Python / ngspice / Spectre)", fontsize=17)
    _apply_style(ax)
    ax.legend(loc="best", fontsize=10)
    fig.tight_layout()
    fig.savefig(out_dir / "delay_step.svg", format="svg")
    plt.close(fig)


def _plot_hysteresis(root: Path, out_dir: Path) -> None:
    fig, ax = _new_fig()
    plotted = False
    for idx, eng in enumerate(LABELS):
        data = _load_csv(root / eng / "hysteresis_waveform.csv")
        if "vip" in data and "v_out" in data and len(data["vip"]) >= 4:
            n = len(data["vip"]) // 2
            ax.plot(
                data["vip"][:n] * 1e3,
                data["v_out"][:n],
                STYLES[idx],
                color=COLORS[idx],
                lw=LWS[idx],
                label=f"{eng} (up)",
            )
            ax.plot(
                data["vip"][n : 2 * n] * 1e3,
                data["v_out"][n : 2 * n],
                STYLES[idx],
                color=COLORS[idx],
                lw=LWS[idx] * 0.85,
                alpha=0.75,
                label=f"{eng} (down)",
            )
            plotted = True
    if not plotted:
        plt.close(fig)
        return
    ax.set_xlim(490.0, 520.0)
    ax.set_xlabel("Input Voltage vip (mV)", fontsize=13)
    ax.set_ylabel("Output Voltage v_out (V)", fontsize=13)
    ax.set_title("Comparator Hysteresis Loop (Python / ngspice / Spectre)", fontsize=17)
    _apply_style(ax)
    ax.legend(loc="best", fontsize=10)
    fig.tight_layout()
    fig.savefig(out_dir / "hysteresis_sweep.svg", format="svg")
    plt.close(fig)


def _measure_step_tpd_s(data: dict[str, np.ndarray], cfg: ComparatorConfig, t_step_s: float) -> float:
    t = data.get("time", data.get("time_s", np.array([])))
    v = data.get("v_out", data.get("v_out_v", np.array([])))
    clk = data.get("clk", np.array([]))
    if len(t) < 2 or len(v) < 2:
        return float("nan")
    t_ref = t_step_s
    if len(clk) == len(t):
        clk_idx = np.where((t[:-1] >= t_step_s - 1e-12) & (clk[:-1] < 0.5) & (clk[1:] >= 0.5))[0]
        if len(clk_idx) > 0:
            t_ref = float(t[int(clk_idx[0]) + 1])
    v_mid = 0.5 * (cfg.voh_v + cfg.vol_v)
    idx = np.where((t[:-1] >= t_ref - 1e-12) & (v[:-1] < v_mid) & (v[1:] >= v_mid))[0]
    if len(idx) == 0:
        return float("nan")
    k = int(idx[0])
    return float(0.5 * (t[k] + t[k + 1]) - t_ref)


def _plot_delay_cload(out_dir: Path) -> None:
    import tempfile

    cfg = ComparatorConfig()
    base_imp = ComparatorImpairmentConfig()
    sweep = BenchSweepConfig()
    t_step_s = 1.0 / cfg.fs_hz
    c_vals = list(sweep.c_load_values_f)
    c_ff = np.array(c_vals, dtype=float) * 1e15

    table = simulate_delay_vs_cload(cfg, base_imp, c_vals, sweep.overdrive_v)
    t_py = np.array([r.t_pd_model_s for r in table.rows], dtype=float) * 1e9

    t_ng = []
    t_sp = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        for i, cl in enumerate(c_vals):
            imp_i = ComparatorImpairmentConfig(c_load_f=cl)
            try:
                ng = run_ngspice_delay(output_dir=tmp_root / f"ng_{i}", cfg=cfg, imp=imp_i, bench=sweep)
                t_ng.append(_measure_step_tpd_s(ng, cfg, t_step_s) * 1e9)
            except Exception:
                t_ng.append(float("nan"))
            try:
                sp = run_spectre_delay(output_dir=tmp_root / f"sp_{i}", cfg=cfg, imp=imp_i, bench=sweep)
                t_sp.append(_measure_step_tpd_s(sp, cfg, t_step_s) * 1e9)
            except Exception:
                t_sp.append(float("nan"))

    fig, ax = _new_fig()
    ax.plot(c_ff, t_py, "o-", color=COLORS[0], lw=LWS[0], ms=7, label="python (model)")
    if np.any(np.isfinite(t_ng)):
        ax.plot(c_ff, t_ng, "s--", color=COLORS[1], lw=LWS[1], ms=6.5, label="ngspice")
    if np.any(np.isfinite(t_sp)):
        ax.plot(c_ff, t_sp, "D:", color=COLORS[2], lw=LWS[2], ms=6.0, label="spectre")
    ax.set_xlabel("Output Load Capacitance C_load (fF)", fontsize=13)
    ax.set_ylabel("Propagation Delay t_pd (ns)", fontsize=13)
    ax.set_title("Comparator Propagation Delay vs Capacitive Load (Python / ngspice / Spectre)", fontsize=15)
    _apply_style(ax)
    ax.legend(loc="best", fontsize=10)
    fig.tight_layout()
    fig.savefig(out_dir / "delay_vs_cload.svg", format="svg")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate 3-engine overlay SVGs for comparator-model.")
    parser.add_argument("--input-root", type=Path, default=_ROOT / "outputs" / "parity_nonideal")
    parser.add_argument("--output-dir", type=Path, default=_ROOT / "outputs" / "compare")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    _plot_trip(args.input_root, args.output_dir)
    _plot_delay(args.input_root, args.output_dir)
    _plot_hysteresis(args.input_root, args.output_dir)
    _plot_delay_cload(args.output_dir)
    print(f"Wrote overlay SVGs to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

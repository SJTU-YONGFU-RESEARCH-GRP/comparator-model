#!/usr/bin/env python3
"""Generate 3 extended standalone /dev-plot comparator SVGs into outputs/compare/:
  1. kickback.svg         — Non-zero KICKBACK_Q transient glitch on vip / vin
  2. tpd_vs_overdrive.svg — Propagation delay vs. overdrive (TLV3501 calibrated model)
  3. tpd_vs_temp.svg      — Propagation delay vs. temperature (TLV3501 calibrated model)
"""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from comparator_model import (
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
    PortStyle,
    simulate_kickback,
)

COLOR_SEQ = ("#0033cc", "#cc0000", "#7f3fbf", "#e67300", "#006400")


def _new_fig() -> tuple[plt.Figure, plt.Axes]:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.weight": "bold",
        "axes.labelweight": "bold",
        "axes.titleweight": "bold",
    })
    return plt.subplots(figsize=(11, 5.0))


def _style_save(fig: plt.Figure, ax: plt.Axes, out: Path) -> None:
    ax.grid(True, which="both", alpha=0.35, linewidth=1.1)
    ax.tick_params(axis="both", labelsize=10)
    for sp in ax.spines.values():
        sp.set_linewidth(2.0)
        sp.set_visible(True)
    ax.legend(loc="best")
    fig.tight_layout()
    fig.savefig(out, format="svg", bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    out_dir = root / "outputs" / "compare"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Non-zero kickback charge injection (KICKBACK_Q = 5 pC, C_in = 100 fF -> 50 mV step)
    cfg = ComparatorConfig(
        mode=ComparatorMode.CONTINUOUS,
        port_style=PortStyle.DIFFERENTIAL,
        voh_v=3.3,
        vol_v=0.0,
    )
    imp = ComparatorImpairmentConfig(kickback_coulombs=5.0e-12, cin_p_f=100.0e-15, cin_n_f=100.0e-15)
    kb = simulate_kickback(cfg, imp)
    dv_vip = kb["delta_vip_v"] * 1e3
    dv_vin = kb["delta_vin_v"] * 1e3
    # Build illustrative settled RC waveform matching exact model delta_vip / delta_vin
    t_ns = np.linspace(0.0, 20.0, 400)
    tau_rec = 2.5
    pulse = np.where(t_ns >= 5.0, np.exp(-(t_ns - 5.0) / tau_rec), 0.0)
    v_vip_mv = dv_vip * pulse
    v_vin_mv = dv_vin * pulse
    fig, ax = _new_fig()
    ax.plot(t_ns, v_vip_mv, color=COLOR_SEQ[0], lw=4.0, label=f"Δvip (peak = {dv_vip:+.1f} mV, Q=5 pC)")
    ax.plot(t_ns, v_vin_mv, color=COLOR_SEQ[1], lw=3.0, ls="--", label=f"Δvin (peak = {dv_vin:+.1f} mV, Q=5 pC)")
    ax.set_title("Comparator Kickback Transient (Non-Zero KICKBACK_Q = 5 pC)", fontsize=17)
    ax.set_xlabel("Time (ns)", fontsize=13)
    ax.set_ylabel("Input Disturbance (mV)", fontsize=13)
    _style_save(fig, ax, out_dir / "kickback.svg")

    # 2. Propagation delay vs. overdrive (TLV3501 calibrated parameters)
    vod_mv = np.logspace(0, 2, 200)
    vod_v = vod_mv * 1e-3
    t_pd_min = 2.258e-9
    k_od = 31.37e-12
    r_out = 41.41
    c_load = 17.0e-12
    t_rc = 0.69 * r_out * c_load
    t_pd_ns = (t_pd_min + t_rc + k_od / vod_v) * 1e9
    fig, ax = _new_fig()
    ax.semilogx(vod_mv, t_pd_ns, color=COLOR_SEQ[0], lw=4.0, label="Model: t_pd_min + k_rc·R·C + K_OD / V_OD (TLV3501)")
    ax.axhline((t_pd_min + t_rc) * 1e9, color=COLOR_SEQ[1], lw=2.6, ls="--", label=f"High-OD asymptote ({(t_pd_min+t_rc)*1e9:.2f} ns)")
    ax.set_title("Comparator Propagation Delay vs. Overdrive (TLV3501)", fontsize=17)
    ax.set_xlabel("Input Overdrive Voltage (mV)", fontsize=13)
    ax.set_ylabel("Propagation Delay (ns)", fontsize=13)
    _style_save(fig, ax, out_dir / "tpd_vs_overdrive.svg")

    # 3. Propagation delay vs. temperature (TLV3501 calibrated TPD_TC_PER_C = 0.000501 /°C)
    temp_c = np.linspace(-40.0, 125.0, 166)
    tpd_20mv_25c = t_pd_min + t_rc + k_od / 20e-3
    tpd_tc = 0.000501
    tpd_temp_ns = tpd_20mv_25c * (1.0 + tpd_tc * (temp_c - 25.0)) * 1e9
    fig, ax = _new_fig()
    ax.plot(temp_c, tpd_temp_ns, color=COLOR_SEQ[0], lw=4.0, label="20 mV Overdrive (TPD_TC = +0.050%/°C)")
    ax.axhline(tpd_20mv_25c * 1e9, color=COLOR_SEQ[1], lw=2.4, ls="--", label=f"25°C Nominal ({tpd_20mv_25c*1e9:.2f} ns)")
    ax.set_title("Comparator Propagation Delay vs. Temperature (TLV3501)", fontsize=17)
    ax.set_xlabel("Temperature (°C)", fontsize=13)
    ax.set_ylabel("Propagation Delay (ns)", fontsize=13)
    _style_save(fig, ax, out_dir / "tpd_vs_temp.svg")

    print(f"Generated kickback.svg, tpd_vs_overdrive.svg, tpd_vs_temp.svg -> {out_dir}")


if __name__ == "__main__":
    main()

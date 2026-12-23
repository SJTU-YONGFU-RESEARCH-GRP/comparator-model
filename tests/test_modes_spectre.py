"""Cadence Spectre verification for MODE=1/2 metastability, live OD, TPD_VS, and ESD clamp."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pytest

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode
from comparator_model.io import package_root
from comparator_model.model import estimate_supply_current_a, propagation_delay_s, resolve_time_s
from comparator_model.spectre_engine import find_spectre_executable, read_spectre_nutascii


def _has_spectre() -> bool:
    try:
        find_spectre_executable()
        return True
    except Exception:
        return False


pytestmark_spectre = pytest.mark.skipif(not _has_spectre(), reason="Spectre not installed")


def _run_va(tmp: Path, name: str, body: str) -> dict[str, np.ndarray]:
    va = (package_root() / "veriloga" / "configurable_comparator.va").resolve()
    scs = tmp / f"{name}.scs"
    raw = tmp / f"{name}.nutascii"
    scs.write_text(f'simulator lang=spectre\nahdl_include "{va}"\n' + body, encoding="utf-8")
    exe = find_spectre_executable()
    subprocess.run(
        [exe, str(scs), "-format", "nutascii", "-raw", str(raw)],
        check=True,
        cwd=tmp,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    return read_spectre_nutascii(raw)


def _rise_time(t: np.ndarray, v: np.ndarray, v_mid: float) -> float:
    idx = np.where((v[:-1] < v_mid) & (v[1:] >= v_mid))[0]
    assert len(idx) > 0, "Expected rising edge on v_out"
    k = int(idx[0])
    return float(0.5 * (t[k] + t[k + 1]))


@pytestmark_spectre
def test_spectre_mode2_latched_metastability_matches_python() -> None:
    """MODE=2 Spectre resolve delay matches Python T_RESOLVE_0 + K_META*tau*ln(V_META/v_od)."""
    vod = 1.0e-3
    imp = ComparatorImpairmentConfig(
        r_out_ohm=500.0,
        c_load_f=200e-15,
        t_pd_min_s=50e-12,
        k_rc=1.0,
        k_od=1e-12,
        t_resolve_0_s=100e-12,
        k_meta=1.0,
        v_meta_v=10e-3,
    )
    expected_delay = propagation_delay_s(vod, imp) + resolve_time_s(vod, imp)
    with tempfile.TemporaryDirectory() as td:
        w = _run_va(
            Path(td),
            "mode2_meta",
            f"""
VIP (vip 0) vsource dc={0.5 + vod:.9g}
VIN (vin 0) vsource dc=0.5
CLK (clk 0) vsource type=pulse val0=0 val1=1 delay=1n rise=10p fall=10p width=2n period=5n
XCMP (vip vin clk v_out) configurable_comparator MODE=2 PORT_STYLE=0 VOH_V=1 VOL_V=0 \\
    R_OUT_OHM={imp.r_out_ohm} C_LOAD_F={imp.c_load_f} T_PD_MIN={imp.t_pd_min_s} \\
    K_RC={imp.k_rc} K_OD={imp.k_od} T_RESOLVE_0={imp.t_resolve_0_s} \\
    K_META={imp.k_meta} V_META={imp.v_meta_v} TR=1p TF=1p
save v_out
tran tran stop=3n maxstep=5p
""",
        )
    # Clock crosses 0.5 at 1.005 ns
    t_delay = _rise_time(w["time"], w["v_out"], 0.5) - 1.005e-9
    rel_err = abs(t_delay - expected_delay) / expected_delay
    assert rel_err < 0.02, f"t_delay={t_delay}, expected={expected_delay}, rel_err={rel_err}"


@pytestmark_spectre
def test_spectre_mode0_live_overdrive_without_vod_min_override() -> None:
    """MODE=0 with ENABLE_LIVE_OD=1 measures true 20 mV step overdrive automatically."""
    t_base = 2.0e-9
    k_od = 30.0e-12
    vod = 0.020
    expected_delay = t_base + k_od / vod  # 3.500 ns
    with tempfile.TemporaryDirectory() as td:
        w = _run_va(
            Path(td),
            "mode0_live_od",
            f"""
VIP (vip 0) vsource type=pulse val0={2.5 - vod} val1={2.5 + vod} delay=10n rise=10p fall=10p width=20n period=50n
VIN (vin 0) vsource dc=2.5
CLK (clk 0) vsource dc=0
XCMP (vip vin clk v_out) configurable_comparator MODE=0 PORT_STYLE=0 VOH_V=5 VOL_V=0 \\
    R_OUT_OHM=0 C_LOAD_F=0 T_PD_MIN={t_base} K_OD={k_od} \\
    ENABLE_LIVE_OD=1 T_OD_PROBE_S=50p TR=1p TF=1p
save v_out
tran tran stop=20n maxstep=10p
""",
        )
    t_delay = _rise_time(w["time"], w["v_out"], 2.5) - 10.005e-9
    rel_err = abs(t_delay - expected_delay) / expected_delay
    assert rel_err < 0.01, f"t_delay={t_delay}, expected={expected_delay}, rel_err={rel_err}"


@pytestmark_spectre
def test_spectre_tpd_vs_scaling() -> None:
    """TPD_VS_PER_V scales propagation delay when supply voltage shifts from VS_NOM_V."""
    t_base = 4.0e-9
    tpd_vs = -0.10  # -10%/V
    with tempfile.TemporaryDirectory() as td:
        w = _run_va(
            Path(td),
            "tpd_vs",
            f"""
VIP (vip 0) vsource type=pulse val0=1.48 val1=1.52 delay=5n rise=10p fall=10p width=15n period=40n
VIN (vin 0) vsource dc=1.5
CLK (clk 0) vsource dc=0
XCMP (vip vin clk v_out) configurable_comparator MODE=0 PORT_STYLE=0 VOH_V=3 VOL_V=0 \\
    VS_NOM_V=5.0 TPD_VS_PER_V={tpd_vs} R_OUT_OHM=0 C_LOAD_F=0 T_PD_MIN={t_base} K_OD=0 TR=1p TF=1p
save v_out
tran tran stop=15n maxstep=10p
""",
        )
    expected = t_base * (1.0 + tpd_vs * (3.0 - 5.0))  # 4.8 ns
    t_delay = _rise_time(w["time"], w["v_out"], 1.5) - 5.005e-9
    assert abs(t_delay - expected) / expected < 0.01


@pytestmark_spectre
def test_spectre_input_esd_clamp_conducts() -> None:
    """ENABLE_INPUT_CLAMP=1 conducts clamp current when V(vip) exceeds VOH + V_CLAMP_DROP_V."""
    with tempfile.TemporaryDirectory() as td:
        w = _run_va(
            Path(td),
            "esd_clamp",
            """
VIP (vip 0) vsource dc=6.7
VIN (vin 0) vsource dc=2.5
CLK (clk 0) vsource dc=0
XCMP (vip vin clk v_out) configurable_comparator MODE=0 PORT_STYLE=0 VOH_V=5 VOL_V=0 \\
    ENABLE_INPUT_CLAMP=1 R_CLAMP_OHM=100 V_CLAMP_DROP_V=0.7
save VIP:p
tran tran stop=1n maxstep=100p
""",
        )
    # Current entering vip = (6.7 - 5.7) / 100 = 10 mA -> vsource current = -10 mA
    i_src = float(np.mean(w["VIP:p"]))
    assert math.isclose(abs(i_src), 0.010, rel_tol=0.05), f"i_src={i_src}"


def test_estimate_supply_current_a() -> None:
    """Supply current helper accounts for active IQ, dynamic Csw*V*f, and shutdown IQSD."""
    cfg = ComparatorConfig(voh_v=5.0, vol_v=0.0)
    imp = ComparatorImpairmentConfig(iq_a=3.2e-3, iqsd_a=2.0e-6, c_sw_f=10e-12)
    assert math.isclose(estimate_supply_current_a(cfg, imp, freq_hz=10e6), 3.2e-3 + 5e-4, rel_tol=1e-9)
    imp_sd = ComparatorImpairmentConfig(iq_a=3.2e-3, iqsd_a=2.0e-6, shdn_active=True)
    assert math.isclose(estimate_supply_current_a(cfg, imp_sd, freq_hz=10e6), 2.0e-6, rel_tol=1e-9)

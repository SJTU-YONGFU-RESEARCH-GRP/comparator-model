"""Tests for native ngspice hysteresis and kickback benches."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from comparator_model.config import (
    BenchSweepConfig,
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
)
from comparator_model.compare import within_relative_tol
from comparator_model.kickback import kickback_from_waveform, simulate_kickback
from comparator_model.ngspice_engine import (
    find_ngspice_executable,
    ngspice_needs_finalize,
    render_hysteresis_sweep_netlist,
    render_kickback_step_netlist,
    run_hysteresis_sweep_testbench,
    run_kickback_step_testbench,
)
from comparator_model.static import (
    hysteresis_from_concatenated_waveform,
    simulate_hysteresis_sweep,
)

pytestmark_ngspice = pytest.mark.skipif(
    find_ngspice_executable() is None,
    reason="ngspice not on PATH",
)


def test_ngspice_hysteresis_uses_diff_export_finalize() -> None:
    """Hysteresis exports native v_diff and replays decisions in Python."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    imp = ComparatorImpairmentConfig(
        hysteresis_v=5e-3,
        sigma_noise_v=1e-3,
        kickback_coulombs=10e-15,
    )
    assert ngspice_needs_finalize(cfg, imp, netlist_stem="hysteresis_sweep") is True


def test_ngspice_kickback_always_native() -> None:
    """Kickback bench never uses Python finalize in ngspice."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    imp = ComparatorImpairmentConfig(
        hysteresis_v=5e-3,
        sigma_noise_v=1e-3,
        kickback_coulombs=10e-15,
    )
    assert ngspice_needs_finalize(cfg, imp, netlist_stem="kickback_step") is False


def test_render_ngspice_hysteresis_exports_v_diff() -> None:
    """Hysteresis netlist exports v_diff for Python replay."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    imp = ComparatorImpairmentConfig(
        hysteresis_v=5e-3,
        t_pd_min_s=50e-12,
        k_rc=1.0,
        k_od=1e-9,
    )
    netlist = render_hysteresis_sweep_netlist(cfg, imp)
    assert "Bv_diff" in netlist
    assert "v(v_diff)" in netlist
    assert "Bv_diff_eff" not in netlist


def test_render_ngspice_kickback_has_soft_input() -> None:
    """Kickback netlist drives vip through vip_stim, Rin_kb, and charge attachments."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    imp = ComparatorImpairmentConfig(kickback_coulombs=10e-15)
    netlist = render_kickback_step_netlist(cfg, imp)
    assert "vip_stim" in netlist
    assert "Rin_kb" in netlist
    assert "RIN_KB" in netlist
    assert "Bkick_p" in netlist
    assert "Bkick_n" in netlist
    assert "Cinp" in netlist
    assert "Cinn" in netlist
    assert "v(v_out)" in netlist


@pytestmark_ngspice
def test_ngspice_hysteresis_matches_python() -> None:
    """ngspice hysteresis width agrees with Python within parity tolerance."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    imp = ComparatorImpairmentConfig(hysteresis_v=5e-3)
    bench = BenchSweepConfig(vip_span_v=0.2, vip_points=100)
    python_sweep = simulate_hysteresis_sweep(
        cfg,
        imp,
        vip_span_v=bench.vip_span_v,
        num_points=bench.vip_points,
    )

    with tempfile.TemporaryDirectory() as tmp:
        raw = run_hysteresis_sweep_testbench(
            output_dir=Path(tmp),
            cfg=cfg,
            imp=imp,
            bench=bench,
        )
        ngspice_sweep = hysteresis_from_concatenated_waveform(
            raw["vip"],
            raw["v_out"],
            cfg,
            num_points=bench.vip_points,
        )

    dx_v = (2.0 * bench.vip_span_v) / max(bench.vip_points - 1, 1)
    assert abs(
        python_sweep["hysteresis_measured_v"] - ngspice_sweep["hysteresis_measured_v"]
    ) <= dx_v


@pytestmark_ngspice
def test_ngspice_native_kickback_matches_python() -> None:
    """Native ngspice kickback delta_vip agrees with Python macromodel."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    imp = ComparatorImpairmentConfig(kickback_coulombs=10e-15)
    python_result = simulate_kickback(cfg, imp)

    with tempfile.TemporaryDirectory() as tmp:
        raw = run_kickback_step_testbench(
            output_dir=Path(tmp),
            cfg=cfg,
            imp=imp,
        )
        ngspice_result = kickback_from_waveform(
            raw["time"],
            raw["vip"],
            raw["vin"],
            raw["v_out"],
            cfg,
            imp,
        )

    assert within_relative_tol(
        python_result["delta_vip_v"],
        ngspice_result["delta_vip_v"],
        rtol=0.02,
        near_zero_atol=2e-7,
    )

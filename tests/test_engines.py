"""Tests for ngspice and Spectre engine stubs."""

from __future__ import annotations

import shutil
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
from comparator_model.ngspice_engine import (
    NgspiceNotFoundError,
    find_ngspice_executable,
    render_trip_sweep_netlist,
    require_ngspice,
)
from comparator_model.spectre_engine import (
    SpectreNotFoundError,
    find_spectre_executable,
    render_spectre_netlist,
    run_hysteresis_sweep_testbench,
    spectre_needs_finalize,
)
from comparator_model.static import (
    hysteresis_from_concatenated_waveform,
    simulate_hysteresis_sweep,
)


def _spectre_available() -> bool:
    """Return True when Spectre executable is discoverable."""
    try:
        find_spectre_executable()
        return True
    except SpectreNotFoundError:
        return False


pytestmark_ngspice = pytest.mark.skipif(
    find_ngspice_executable() is None,
    reason="ngspice not on PATH",
)

pytestmark_spectre = pytest.mark.skipif(
    not _spectre_available(),
    reason="spectre not on PATH",
)


def test_find_ngspice_skips_when_missing() -> None:
    """find_ngspice_executable returns None when ngspice is absent."""
    if shutil.which("ngspice") is None and shutil.which("ngspice-shared") is None:
        assert find_ngspice_executable() is None
        with pytest.raises(NgspiceNotFoundError):
            require_ngspice()
    else:
        assert find_ngspice_executable() is not None


def test_find_spectre_skips_when_missing() -> None:
    """find_spectre_executable raises when spectre is absent."""
    if shutil.which("spectre") is None:
        with pytest.raises(SpectreNotFoundError):
            find_spectre_executable()
    else:
        assert find_spectre_executable()


@pytestmark_ngspice
def test_render_ngspice_trip_netlist() -> None:
    """ngspice netlist renderer runs when ngspice is available."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    imp = ComparatorImpairmentConfig()
    netlist = render_trip_sweep_netlist(cfg, imp)
    assert "Vvip" in netlist
    assert "TSTOP" in netlist


@pytestmark_spectre
def test_spectre_executable_discoverable() -> None:
    """Spectre binary is discoverable when installed."""
    assert find_spectre_executable()


def test_render_spectre_trip_pwl_matches_ngspice_grid() -> None:
    """Spectre trip bench uses the same N-point vip ramp as ngspice/Python."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    imp = ComparatorImpairmentConfig()
    repo = Path(__file__).resolve().parents[1]
    template = repo / "testbench" / "spectre" / "trip_sweep.scs"
    netlist = render_spectre_netlist(template, cfg=cfg, imp=imp)
    assert "VVIP (vip 0) vsource type=pwl wave=[" in netlist
    assert "vip_start t_stop vip_stop" not in netlist
    assert netlist.count("e-") >= 500


def test_spectre_hysteresis_always_native() -> None:
    """Hysteresis sweep never uses Python finalize in Spectre."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    imp = ComparatorImpairmentConfig(hysteresis_v=5e-3, sigma_noise_v=1e-3)
    assert spectre_needs_finalize(cfg, imp, netlist_stem="hysteresis_sweep") is False


def test_render_spectre_hysteresis_zeros_output_delay() -> None:
    """Hysteresis netlist disables propagation delay for static width extraction."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    imp = ComparatorImpairmentConfig(hysteresis_v=5e-3, t_pd_min_s=50e-12, k_rc=1.0, k_od=1e-9)
    repo = Path(__file__).resolve().parents[1]
    template = repo / "testbench" / "spectre" / "hysteresis_sweep.scs"
    netlist = render_spectre_netlist(template, cfg=cfg, imp=imp)
    assert "parameters t_pd_min=0" in netlist
    assert "parameters k_rc=0" in netlist
    assert "parameters k_od=0" in netlist


def test_spectre_trip_native_only_when_va_can_handle() -> None:
    """Trip sweep uses native VA only for continuous ideal impairments."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CONTINUOUS)
    imp = ComparatorImpairmentConfig()
    assert spectre_needs_finalize(cfg, imp, netlist_stem="trip_sweep") is False

    clocked = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED)
    assert spectre_needs_finalize(clocked, imp, netlist_stem="trip_sweep") is True

    noisy = ComparatorImpairmentConfig(sigma_noise_v=1e-3)
    assert spectre_needs_finalize(cfg, noisy, netlist_stem="trip_sweep") is True


@pytestmark_spectre
def test_spectre_native_hysteresis_matches_python() -> None:
    """Native Spectre hysteresis width agrees with Python within parity tolerance."""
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
        spectre_sweep = hysteresis_from_concatenated_waveform(
            raw["vip"],
            raw["v_out"],
            cfg,
            num_points=bench.vip_points,
        )

    assert within_relative_tol(
        python_sweep["hysteresis_measured_v"],
        spectre_sweep["hysteresis_measured_v"],
        rtol=0.02,
        near_zero_atol=2e-5,
    )

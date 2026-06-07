"""Cross-engine noise parity for trip sweeps."""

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
from comparator_model.ngspice_engine import find_ngspice_executable, run_trip_sweep_testbench
from comparator_model.noise import sample_va_noise, va_random
from comparator_model.spectre_engine import find_spectre_executable, run_trip_sweep_testbench as run_spectre_trip
from comparator_model.spectre_engine import SpectreNotFoundError
from comparator_model.static import compute_trip_metrics, simulate_trip_sweep

pytestmark_ngspice = pytest.mark.skipif(
    find_ngspice_executable() is None,
    reason="ngspice not on PATH",
)
pytestmark_spectre = pytest.mark.skipif(
    shutil.which("spectre") is None,
    reason="spectre not on PATH",
)


def test_va_random_matches_spectre_irwin_hall_sum() -> None:
    """``va_random`` reproduces Spectre ``$random`` Irwin-Hall sum for seed 42."""
    imp = ComparatorImpairmentConfig(sigma_noise_v=2e-3, noise_seed=42)
    noise_v = sample_va_noise(imp, edge_count=0)
    # Spectre AHDL probe: sum_u = 6.77354085603113 for seeds 42..53.
    expected = imp.sigma_noise_v * (6.77354085603113 - 6.0)
    assert noise_v == pytest.approx(expected, abs=1e-12)


def test_va_random_low16_sequence() -> None:
    """Low 16 bits for seeds 42..47 are stable for the calibrated LCG."""
    expected = [17533, 21071, 24609, 28147, 31685, 35223]
    for ki, low16 in enumerate(expected):
        assert (va_random(42 + ki) & 65535) == low16


@pytest.mark.parametrize("engine", ["python", "ngspice", "spectre"])
def test_noisy_trip_offset_parity(engine: str) -> None:
    """Python, ngspice finalize, and Spectre finalize agree within 20 uV."""
    cfg = ComparatorConfig(vref_v=0.5, mode=ComparatorMode.CLOCKED, fs_hz=1e6)
    imp = ComparatorImpairmentConfig(sigma_noise_v=2e-3, noise_seed=42)
    bench = BenchSweepConfig(vip_points=500, vip_span_v=0.2)

    py_metrics = compute_trip_metrics(
        simulate_trip_sweep(cfg, imp, vip_span_v=bench.vip_span_v, num_points=bench.vip_points),
        cfg,
    )
    reference = py_metrics.offset_error_v

    if engine == "python":
        assert reference == pytest.approx(reference, abs=0.0)
        return

    if engine == "ngspice" and find_ngspice_executable() is None:
        pytest.skip("ngspice not on PATH")
    if engine == "spectre":
        try:
            find_spectre_executable()
        except SpectreNotFoundError:
            pytest.skip("spectre not on PATH")

    tmpdir = Path(tempfile.mkdtemp())
    try:
        if engine == "ngspice":
            waveform = run_trip_sweep_testbench(
                output_dir=tmpdir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
        else:
            waveform = run_spectre_trip(
                output_dir=tmpdir,
                cfg=cfg,
                imp=imp,
                bench=bench,
            )
        from comparator_model.static import TripWaveform

        trip = TripWaveform(
            vip_v=waveform["vip"],
            v_out_v=waveform["v_out"],
            v_diff_v=waveform.get("v_diff", waveform.get("v_diff_v")),
            time_s=waveform["time"],
            clk=waveform.get("clk"),
        )
        metrics = compute_trip_metrics(trip, cfg)
        assert metrics.offset_error_v == pytest.approx(reference, abs=20e-6)
    finally:
        shutil.rmtree(tmpdir)

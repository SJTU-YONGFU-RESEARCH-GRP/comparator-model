"""Tests for ngspice and Spectre engine stubs."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig, ComparatorMode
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

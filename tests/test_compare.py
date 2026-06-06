"""Smoke tests for cross-engine comparison."""

from __future__ import annotations

import json
from pathlib import Path

from comparator_model.compare import compare_engine_metrics, format_compare_table


def _write_metrics(path: Path, metrics: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")


def test_compare_module_smoke(tmp_path: Path) -> None:
    """compare_engine_metrics passes when engine metrics agree."""
    shared = {
        "trip": {"offset_error_v": 1e-4},
        "delay": {"t_pd_measured_s": 80e-12},
        "hysteresis": {"hysteresis_measured_v": 2e-3},
        "kickback": {"delta_vip_v": -10e-3},
    }
    for engine in ("python", "ngspice"):
        (tmp_path / engine).mkdir(parents=True, exist_ok=True)
        _write_metrics(tmp_path / engine / "comparator_metrics.json", shared)
    result = compare_engine_metrics(tmp_path, engines=("python", "ngspice"))
    assert result.passed is True
    assert result.engines_compared == ("python", "ngspice")
    table = format_compare_table(result)
    assert "trip.offset_error_v" in table
    assert "PASS" in table

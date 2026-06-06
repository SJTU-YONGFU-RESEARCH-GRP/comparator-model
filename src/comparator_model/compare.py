"""Cross-engine metric comparison for comparator-model."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_ENGINES = ("python", "ngspice", "spectre")

REL_TOLERANCE = {
    "offset_error_v": 0.05,
    "t_pd_measured_s": 0.10,
    "hysteresis_measured_v": 0.05,
    "delta_vip_v": 0.05,
}

ABS_TOLERANCE = {
    "offset_error_v": 2.0e-3,
    "t_pd_measured_s": 8.0e-12,
    "hysteresis_measured_v": 1.0e-3,
    "delta_vip_v": 1.0e-6,
}


@dataclass(frozen=True)
class CompareResult:
    """Engine comparison outcome."""

    rows: list[dict[str, Any]]
    passed: bool
    engines_compared: tuple[str, ...]


def _load_metrics(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _metric_value(metrics: dict[str, Any], key: str) -> float | None:
    parts = key.split(".")
    node: Any = metrics
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    if node is None or (isinstance(node, float) and node != node):
        return None
    return float(node)


def compare_engine_metrics(
    output_root: Path,
    *,
    engines: tuple[str, ...] = DEFAULT_ENGINES,
    metric_keys: tuple[str, ...] = (
        "trip.offset_error_v",
        "delay.t_pd_measured_s",
        "hysteresis.hysteresis_measured_v",
        "kickback.delta_vip_v",
    ),
) -> CompareResult:
    """Compare bench metrics across simulation engines.

    Args:
        output_root: Root directory containing per-engine subfolders.
        engines: Engine names to compare.
        metric_keys: Dot-separated metric paths in ``comparator_metrics.json``.

    Returns:
        CompareResult with per-metric spread and pass/fail status.
    """
    rows: list[dict[str, Any]] = []
    passed = True
    active_engines = tuple(e for e in engines if (output_root / e).is_dir())
    if len(active_engines) < 2:
        return CompareResult(rows=[], passed=True, engines_compared=active_engines)

    for metric_key in metric_keys:
        values: dict[str, float] = {}
        for engine in active_engines:
            metrics_path = output_root / engine / "comparator_metrics.json"
            val = _metric_value(_load_metrics(metrics_path), metric_key)
            if val is not None:
                values[engine] = val
        if len(values) < 2:
            continue

        vmin = min(values.values())
        vmax = max(values.values())
        span = vmax - vmin
        metric_tail = metric_key.split(".")[-1]
        abs_tol = ABS_TOLERANCE.get(metric_tail)
        rel_tol = REL_TOLERANCE.get(metric_tail, 0.05)
        ref = max(abs(vmax), abs(vmin), 1e-30)
        if abs_tol is not None and ref < abs_tol:
            spread = span
            tol = abs_tol
            spread_pct = 100.0 * span / abs_tol if abs_tol > 0.0 else 0.0
            tol_pct = 100.0
            ok = span <= abs_tol
        else:
            spread = span / ref if ref > 0.0 else (0.0 if span == 0.0 else 1.0)
            tol = rel_tol
            spread_pct = 100.0 * spread
            tol_pct = 100.0 * rel_tol
            ok = spread <= rel_tol
        passed = passed and ok
        rows.append(
            {
                "metric": metric_key,
                "values": values,
                "spread_pct": spread_pct,
                "tolerance_pct": tol_pct,
                "passed": ok,
            }
        )

    return CompareResult(
        rows=rows,
        passed=passed,
        engines_compared=active_engines,
    )


def format_compare_table(result: CompareResult) -> str:
    """Render comparison rows as a text table."""
    engine_label = " / ".join(result.engines_compared)
    lines = [
        f"Engine comparison ({engine_label})",
        "",
        f"{'Metric':<32} {'Spread %':>10} {'Tol %':>8} {'OK':>4}",
        "-" * 60,
    ]
    for row in result.rows:
        lines.append(
            f"{row['metric']:<32} {row['spread_pct']:10.2f} "
            f"{row['tolerance_pct']:8.1f} {'yes' if row['passed'] else 'NO':>4}"
        )
        for engine, val in row["values"].items():
            lines.append(f"    {engine}: {val:.6g}")
    lines.append("")
    lines.append("PASS" if result.passed else "FAIL (spread exceeds tolerance)")
    return "\n".join(lines)

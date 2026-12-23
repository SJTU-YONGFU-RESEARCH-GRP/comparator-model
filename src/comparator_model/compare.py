"""Cross-engine metric comparison for comparator-model (Python reference)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

DEFAULT_ENGINES = ("python", "ngspice", "spectre")
DEFAULT_REL_TOL = 0.02
REFERENCE_ENGINE = "python"

# Absolute tolerance when the Python reference is near zero (dac-model LSB-atol pattern).
NEAR_ZERO_ATOL: dict[str, float] = {
    "v_trip_v": 2.0e-5,
    "v_trip_up_v": 2.0e-5,
    "v_trip_dn_v": 2.0e-5,
    "offset_error_v": 2.0e-5,
    "hysteresis_measured_v": 2.0e-5,
    "delta_vip_v": 2.0e-7,
    "delta_vin_v": 2.0e-7,
    "t_pd_model_s": 2.0e-12,
    "t_pd_measured_s": 2.0e-12,
}

ToleranceMode = Literal["relative", "absolute"]


@dataclass(frozen=True)
class CompareRow:
    """One metric comparison vs the Python reference."""

    metric: str
    reference: float
    values: dict[str, float]
    spread: float
    spread_display: str
    limit_display: str
    mode: ToleranceMode
    passed: bool


@dataclass(frozen=True)
class CompareResult:
    """Engine comparison outcome."""

    rows: list[CompareRow]
    passed: bool
    engines_compared: tuple[str, ...]
    reference_engine: str


def within_relative_tol(
    reference: float,
    actual: float,
    *,
    rtol: float = DEFAULT_REL_TOL,
    near_zero_atol: float = 0.0,
) -> bool:
    """Return whether ``actual`` is within tolerance of ``reference``.

    When ``|reference|`` is below ``near_zero_atol``, use absolute error
    ``<= near_zero_atol`` (same pattern as dac-model ``within_relative_tol``).
    Otherwise require relative error ``<= rtol`` (default 2%).
    """
    if not np.isfinite(reference) and not np.isfinite(actual):
        return True
    if not np.isfinite(reference) or not np.isfinite(actual):
        return False

    abs_delta = abs(actual - reference)
    if near_zero_atol > 0.0 and abs(reference) < near_zero_atol:
        return abs_delta <= near_zero_atol

    ref_mag = max(abs(reference), 1e-30)
    return abs_delta / ref_mag <= rtol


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


def _format_limit(mode: ToleranceMode, *, rtol: float, near_zero_atol: float) -> str:
    if mode == "absolute":
        if near_zero_atol >= 1e-3:
            return f"{near_zero_atol * 1e3:.3f} mV"
        if near_zero_atol >= 1e-6:
            return f"{near_zero_atol * 1e6:.3f} µV"
        if near_zero_atol >= 1e-9:
            return f"{near_zero_atol * 1e12:.2f} ps"
        return f"{near_zero_atol:.3g}"
    return f"{100.0 * rtol:.1f}%"


def _format_spread(mode: ToleranceMode, spread: float, *, rtol: float, near_zero_atol: float) -> str:
    if mode == "absolute":
        if spread >= 1e-3:
            return f"{spread * 1e3:.4f} mV"
        if spread >= 1e-6:
            return f"{spread * 1e6:.4f} µV"
        if spread >= 1e-9:
            return f"{spread * 1e12:.2f} ps"
        return f"{spread:.3g}"
    return f"{100.0 * spread:.2f}%"


def compare_engine_metrics(
    output_root: Path,
    *,
    engines: tuple[str, ...] = DEFAULT_ENGINES,
    metric_keys: tuple[str, ...] = (
        "trip.v_trip_v",
        "trip.offset_error_v",
        "delay.t_pd_model_s",
        "delay.t_pd_measured_s",
        "hysteresis.v_trip_up_v",
        "hysteresis.v_trip_dn_v",
        "hysteresis.hysteresis_measured_v",
        "kickback.delta_vip_v",
        "kickback.delta_vin_v",
    ),
    rtol: float = DEFAULT_REL_TOL,
    reference_engine: str = REFERENCE_ENGINE,
) -> CompareResult:
    """Compare bench metrics vs the Python reference engine.

    Args:
        output_root: Root directory containing per-engine subfolders.
        engines: Engine names to compare.
        metric_keys: Dot-separated metric paths in ``comparator_metrics.json``.
        rtol: Relative tolerance vs Python (default 2%).
        reference_engine: Reference engine name (default ``python``).

    Returns:
        CompareResult with per-metric spread and pass/fail status.
    """
    rows: list[CompareRow] = []
    passed = True
    active_engines = tuple(e for e in engines if (output_root / e).is_dir())
    candidates = tuple(e for e in active_engines if e != reference_engine)

    if reference_engine not in active_engines or len(candidates) == 0:
        return CompareResult(
            rows=[],
            passed=True,
            engines_compared=active_engines,
            reference_engine=reference_engine,
        )

    ref_metrics = _load_metrics(output_root / reference_engine / "comparator_metrics.json")

    for metric_key in metric_keys:
        reference = _metric_value(ref_metrics, metric_key)
        if reference is None:
            continue

        metric_tail = metric_key.split(".")[-1]
        near_zero_atol = NEAR_ZERO_ATOL.get(metric_tail, 0.0)
        use_absolute = near_zero_atol > 0.0 and abs(reference) < near_zero_atol
        mode: ToleranceMode = "absolute" if use_absolute else "relative"

        values: dict[str, float] = {reference_engine: reference}
        row_passed = True
        max_spread = 0.0

        for engine in candidates:
            actual = _metric_value(
                _load_metrics(output_root / engine / "comparator_metrics.json"),
                metric_key,
            )
            if actual is None:
                continue
            values[engine] = actual
            ok = within_relative_tol(
                reference,
                actual,
                rtol=rtol,
                near_zero_atol=near_zero_atol,
            )
            row_passed = row_passed and ok
            if use_absolute:
                max_spread = max(max_spread, abs(actual - reference))
            else:
                ref_mag = max(abs(reference), 1e-30)
                max_spread = max(max_spread, abs(actual - reference) / ref_mag)

        if len(values) < 2:
            continue

        passed = passed and row_passed
        rows.append(
            CompareRow(
                metric=metric_key,
                reference=reference,
                values=values,
                spread=max_spread,
                spread_display=_format_spread(mode, max_spread, rtol=rtol, near_zero_atol=near_zero_atol),
                limit_display=_format_limit(mode, rtol=rtol, near_zero_atol=near_zero_atol),
                mode=mode,
                passed=row_passed,
            )
        )

    return CompareResult(
        rows=rows,
        passed=passed,
        engines_compared=active_engines,
        reference_engine=reference_engine,
    )


def format_compare_table(result: CompareResult) -> str:
    """Render comparison rows as a text table."""
    engine_label = " / ".join(result.engines_compared)
    lines = [
        f"Engine comparison vs {result.reference_engine} ({engine_label})",
        "",
        f"{'Metric':<32} {'Mode':<8} {'Limit':>12} {'Spread':>12} {'OK':>4}",
        "-" * 72,
    ]
    for row in result.rows:
        lines.append(
            f"{row.metric:<32} {row.mode:<8} {row.limit_display:>12} "
            f"{row.spread_display:>12} {'yes' if row.passed else 'NO':>4}"
        )
        for engine, val in row.values.items():
            prefix = f"{engine} (ref)" if engine == result.reference_engine else engine
            lines.append(f"    {prefix}: {val:.6g}")
    lines.append("")
    lines.append("PASS" if result.passed else "FAIL (spread exceeds tolerance)")
    return "\n".join(lines)

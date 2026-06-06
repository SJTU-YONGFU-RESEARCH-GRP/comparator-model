"""Markdown report helpers for comparator benches."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_timestamp() -> str:
    """Return an ISO-8601 UTC timestamp for report headers."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _fmt_float(value: float | None, *, unit: str = "") -> str:
    """Format a scalar for Markdown tables."""
    if value is None:
        return "—"
    if value != value:
        return "N/A"
    suffix = f" {unit}" if unit else ""
    return f"{value:.4g}{suffix}"


def write_summary_md(
    path: Path,
    *,
    metrics: dict[str, Any],
    engine: str = "python",
    figures: tuple[tuple[str, str], ...] = (),
) -> Path:
    """Write a bench summary Markdown report.

    Args:
        path: Output ``REPORT.md`` path.
        metrics: JSON-serializable metrics dict (trip, delay, hysteresis, kickback).
        engine: Simulation engine label.
        figures: Optional ``(relative_path, caption)`` figure links.

    Returns:
        Resolved output path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# comparator-model — bench summary",
        "",
        f"- **Generated:** {_utc_timestamp()}",
        f"- **Engine:** {engine}",
        "",
        "## Metrics",
        "",
        "| Key | Value |",
        "| --- | --- |",
    ]

    for key, value in sorted(metrics.items()):
        if isinstance(value, float):
            lines.append(f"| `{key}` | {_fmt_float(value)} |")
        elif isinstance(value, dict):
            for sub_key, sub_val in sorted(value.items()):
                if isinstance(sub_val, float):
                    lines.append(f"| `{key}.{sub_key}` | {_fmt_float(sub_val)} |")
                else:
                    lines.append(f"| `{key}.{sub_key}` | {sub_val} |")
        else:
            lines.append(f"| `{key}` | {value} |")

    if figures:
        lines.extend(["", "## Figures", ""])
        for rel_path, caption in figures:
            lines.append(f"![{caption}]({rel_path})")
            lines.append("")
            lines.append(f"*{caption}*")
            lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_metrics_json(path: Path, metrics: dict[str, Any]) -> Path:
    """Write metrics dict as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return path

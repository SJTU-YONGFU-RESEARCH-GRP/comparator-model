#!/usr/bin/env python3
"""Compare comparator_metrics.json across python, ngspice, and spectre engines."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from comparator_model.compare import (
    DEFAULT_ENGINES,
    CompareResult,
    compare_engine_metrics,
    format_compare_table,
)
from comparator_model.io import package_root

COMPARE_REPORT = "COMPARE_REPORT.md"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare bench metrics across simulation engines under an output root.",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("outputs"),
        help="Root directory containing per-engine subfolders.",
    )
    parser.add_argument(
        "--engines",
        nargs="+",
        choices=DEFAULT_ENGINES,
        default=list(DEFAULT_ENGINES),
        help=f"Engines to compare (default: {' '.join(DEFAULT_ENGINES)}).",
    )
    parser.add_argument(
        "--check-parity",
        action="store_true",
        help="Exit non-zero when any metric exceeds documented tolerance.",
    )
    parser.add_argument(
        "--no-report",
        action="store_true",
        help=f"Do not write {COMPARE_REPORT} under --output-root.",
    )
    return parser.parse_args()


def _write_compare_report(path: Path, result: CompareResult) -> None:
    lines = [
        "# Comparator engine comparison",
        "",
        "```text",
        format_compare_table(result),
        "```",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    args = _parse_args()
    root = args.output_root
    if not root.is_absolute():
        root = package_root() / root

    result = compare_engine_metrics(root, engines=tuple(args.engines))
    print(format_compare_table(result))

    if not args.no_report:
        report_path = root / COMPARE_REPORT
        _write_compare_report(report_path, result)
        print(f"Wrote {report_path}")

    if args.check_parity and not result.passed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

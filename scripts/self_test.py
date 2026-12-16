#!/usr/bin/env python3
"""Run local synthetic smoke tests for the reusable renderer.

No official benchmark data or prepared benchmark answer is used here.
"""

from __future__ import annotations

import csv
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "scripts" / "render_figure.py"
VALIDATE = ROOT / "scripts" / "validate_output.py"


def write_csv(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def run_case(root: Path, name: str, headers: list[str], rows: list[list[object]], args: list[str]) -> None:
    source = root / f"{name}.csv"
    output = root / name
    write_csv(source, headers, rows)
    render_command = [sys.executable, str(RENDER), "--input", str(source), "--output", str(output), "--case-id", name]
    render_command.extend(args)
    subprocess.run(render_command, check=True)
    subprocess.run([sys.executable, str(VALIDATE), "--output", str(output), "--case-id", name], check=True)
    report = (output / "quality_report.json").read_text(encoding="utf-8")
    if '"status": "pass"' not in report:
        raise RuntimeError(f"quality report did not pass for {name}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="research-figure-smoke-") as directory:
        root = Path(directory)
        run_case(
            root,
            "relation",
            ["condition", "dose_mg", "response"],
            [
                ["control", 0, 10.2],
                ["control", 1, 11.1],
                ["treated", 4, 14.4],
                ["treated", 5, 15.0],
                ["treated", 6, 14.1],
            ],
            ["--x", "dose_mg", "--y", "response", "--group", "condition", "--chart", "scatter"],
        )
        run_case(
            root,
            "grouped_missing",
            ["处理", "结果"],
            [["A", 1.2], ["A", 1.8], ["B", 2.5], ["B", 2.7], ["B", ""]],
            ["--group", "处理", "--y", "结果", "--chart", "category"],
        )
        run_case(
            root,
            "time_series",
            ["date", "signal", "batch"],
            [
                ["2026-01-01", 1.0, "x"],
                ["2026-01-01", 1.2, "x"],
                ["2026-01-02", 1.6, "x"],
                ["2026-01-03", 2.0, "x"],
                ["2026-01-01", 0.8, "y"],
                ["2026-01-02", 1.1, "y"],
                ["2026-01-03", 1.5, "y"],
            ],
            ["--x", "date", "--y", "signal", "--group", "batch", "--chart", "time"],
        )
    print("PASS: synthetic relation, grouped/missing, and time-series cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Validate the evidence and export contract emitted by render_figure.py."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(name: str, ok: bool, detail: str, severity: str = "error") -> dict[str, Any]:
    return {"name": name, "status": "pass" if ok else severity, "detail": detail}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"invalid JSON in {path.name}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must contain an object")
    return value


def validate(args: argparse.Namespace) -> int:
    root = Path(args.output).expanduser().resolve()
    checks: list[dict[str, Any]] = []
    required = [
        "figure.svg",
        "figure.png",
        "figure.pdf",
        "figure_data.csv",
        "summary.csv",
        "caption.md",
        "reproduce.py",
        "run_manifest.json",
        "result.json",
    ]
    for relative in required:
        path = root / relative
        checks.append(check(f"file:{relative}", path.is_file() and path.stat().st_size > 0, "present and non-empty"))

    manifest = {}
    result = {}
    try:
        manifest = read_json(root / "run_manifest.json")
        checks.append(check("manifest:json", True, "valid JSON object"))
    except Exception as exc:
        checks.append(check("manifest:json", False, str(exc)))
    try:
        result = read_json(root / "result.json")
        checks.append(check("result:json", True, "valid JSON object"))
    except Exception as exc:
        checks.append(check("result:json", False, str(exc)))

    case_id_ok = result.get("case_id") == args.case_id and manifest.get("case_id") == args.case_id
    checks.append(check("case_id", case_id_ok, f"expected {args.case_id!r}"))
    figure_svg = root / "figure.svg"
    if figure_svg.exists():
        svg_text = figure_svg.read_text(encoding="utf-8", errors="replace")
        checks.append(check("svg:vector", "<svg" in svg_text and "</svg>" in svg_text, "SVG root found"))
        checks.append(check("svg:font", "font-family" in svg_text or "font-size" in svg_text, "font metadata or text styling found", "warn"))
        manifest_font = manifest.get("font", {})
        if manifest_font.get("required"):
            checks.append(
                check(
                    "font:cjk_coverage",
                    bool(manifest_font.get("cjk_glyphs_available")),
                    f"selected font={manifest_font.get('name')}",
                    "warn",
                )
            )
    png = root / "figure.png"
    if png.exists():
        try:
            from PIL import Image

            with Image.open(png) as image:
                width, height = image.size
                dpi = image.info.get("dpi", (0, 0))
                dpi_value = min(float(dpi[0] or 0), float(dpi[1] or 0))
                checks.append(check("png:dimensions", width >= 1000 and height >= 600, f"{width}x{height} pixels", "warn"))
                checks.append(check("png:dpi", dpi_value >= 300, f"metadata dpi={dpi}", "warn"))
                checks.append(check("png:mode", image.mode in {"RGB", "RGBA"}, f"mode={image.mode}"))
        except Exception as exc:
            checks.append(check("png:read", False, f"Pillow could not inspect PNG: {exc}", "warn"))

    data_rows = 0
    data_path = root / "figure_data.csv"
    if data_path.exists():
        try:
            with data_path.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                rows = list(reader)
            data_rows = len(rows)
            checks.append(check("data:rows", data_rows > 0, f"{data_rows} plotted rows"))
            finite_ok = True
            for row in rows:
                for value in row.values():
                    if value is None:
                        continue
                    text = value.strip()
                    if text.lower() in {"nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}:
                        finite_ok = False
            checks.append(check("data:finite", finite_ok, "no literal non-finite values in figure_data.csv"))
        except Exception as exc:
            checks.append(check("data:read", False, str(exc)))
    used_rows = manifest.get("rows", {}).get("used")
    if isinstance(used_rows, int):
        checks.append(check("data:manifest_count", data_rows == used_rows, f"data rows={data_rows}, manifest used={used_rows}"))

    caption_path = root / "caption.md"
    if caption_path.exists():
        caption = caption_path.read_text(encoding="utf-8", errors="replace")
        caption_checks = [
            ("caption:source", "SHA-256" in caption or "source" in caption.lower()),
            ("caption:n", bool(re.search(r"\b\d+\b", caption))),
            ("caption:uncertainty", "Error bars" in caption or "uncertainty" in caption.lower()),
            ("caption:limitations", "Warnings" in caption or "limitations" in caption.lower()),
        ]
        for name, ok in caption_checks:
            checks.append(check(name, ok, "required caption evidence present", "warn"))

    source = manifest.get("source", {})
    source_path = source.get("path")
    source_hash = source.get("sha256")
    checks.append(check("provenance:source", bool(source_path and source_hash), "source path and SHA-256 recorded"))
    if source_path and source_hash and Path(source_path).is_file():
        checks.append(check("provenance:hash", sha256_file(Path(source_path)) == source_hash, "source fingerprint matches at validation time"))
    else:
        checks.append(check("provenance:hash", False, "source unavailable at validation time; manifest hash retained", "warn"))

    quality_text_files = [root / "run_manifest.json", root / "caption.md", root / "reproduce.py", root / "result.json"]
    secret_pattern = re.compile(r"(github_pat_|ghp_[A-Za-z0-9]|sk-[A-Za-z0-9]|BEGIN (RSA|OPENSSH|EC) PRIVATE KEY)")
    secrets_found = []
    for path in quality_text_files:
        if path.exists() and secret_pattern.search(path.read_text(encoding="utf-8", errors="replace")):
            secrets_found.append(path.name)
    checks.append(check("security:no_credentials", not secrets_found, "no token/private-key pattern in output text"))

    hard_failures = [item for item in checks if item["status"] == "error"]
    status = "pass" if not hard_failures else "fail"
    report = {
        "schema_version": "research-figure/quality/1",
        "case_id": args.case_id,
        "status": status,
        "checks": checks,
        "hard_failure_count": len(hard_failures),
        "warning_count": sum(item["status"] == "warn" for item in checks),
    }
    (root / "quality_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if result:
        result["status"] = "completed" if status == "pass" else "partial"
        result["quality_checks"] = checks
        result.setdefault("result", {})["quality_report"] = "quality_report.json"
        result.setdefault("evidence", {}).setdefault("artifacts", [])
        if "quality_report.json" not in result["evidence"]["artifacts"]:
            result["evidence"]["artifacts"].append("quality_report.json")
        (root / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if status == "pass":
        print(f"PASS: {root} ({len(checks)} checks, {report['warning_count']} warnings)")
        return 0
    print(f"FAIL: {root} ({len(hard_failures)} hard failures)", file=sys.stderr)
    for item in hard_failures:
        print(f"- {item['name']}: {item['detail']}", file=sys.stderr)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--case-id", required=True)
    return validate(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Render a conservative, provenance-first scientific figure from a table.

This is a reusable starting point, not a substitute for reading the case data
dictionary. The caller should pass semantic column roles whenever they are
known. The renderer writes both the figure and the evidence needed to rerun it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(2)


def load_scientific_stack():
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.dates as mdates
        from matplotlib import font_manager
        from matplotlib.ft2font import FT2Font
        import matplotlib.pyplot as plt
        import numpy as np
        import pandas as pd
    except Exception as exc:  # pragma: no cover - exercised in missing-runtime cases
        fail(
            "scientific-python is required (pandas, numpy, matplotlib); "
            f"import failed with {type(exc).__name__}: {exc}"
        )
    return matplotlib, mdates, plt, np, pd, font_manager, FT2Font


def choose_font(font_manager, FT2Font, requires_cjk: bool) -> dict[str, Any]:
    """Select a local font and verify CJK coverage when the case needs it."""
    candidates = [
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/NISC18030.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.otf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.otf",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
    ]
    if not requires_cjk:
        return {"name": "DejaVu Sans", "path": None, "cjk_glyphs_available": True, "required": False}
    for candidate in candidates:
        path = Path(candidate)
        if not path.is_file():
            continue
        try:
            charmap = FT2Font(str(path)).get_charmap()
            if all(ord(char) in charmap for char in "处理结果"):
                font_manager.fontManager.addfont(str(path))
                name = font_manager.FontProperties(fname=str(path)).get_name()
                return {"name": name, "path": str(path), "cjk_glyphs_available": True, "required": True}
        except Exception:
            continue
    return {"name": "DejaVu Sans", "path": None, "cjk_glyphs_available": False, "required": True}


def requires_cjk_labels(frame, roles, args) -> bool:
    values: list[str] = [str(value) for value in frame.columns]
    for column in (roles.get("x"), roles.get("y"), roles.get("group")):
        if column and column in frame:
            values.extend(str(value) for value in frame[column].dropna().head(200))
    values.extend(str(value) for value in (args.title, args.x_label, args.y_label, args.unit) if value)
    return any(any("\u3400" <= char <= "\u9fff" for char in value) for value in values)


def json_value(value: Any) -> Any:
    """Convert common numpy/pandas values into JSON-safe values."""
    if value is None:
        return None
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, (datetime,)):
        return value.isoformat()
    if hasattr(value, "isoformat") and not isinstance(value, str):
        try:
            return value.isoformat()
        except Exception:
            pass
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    return value


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(json_value(value), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_case_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "case"


def quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def read_table(path: Path, table: str | None, pd):
    """Read a bounded, explicit table without modifying the source."""
    if not path.exists():
        fail(f"input does not exist: {path}")
    suffix = path.suffix.lower()
    metadata: dict[str, Any] = {
        "path": str(path),
        "sha256": sha256_file(path),
        "format": suffix.lstrip(".") or "text",
    }
    if suffix in {".sqlite", ".sqlite3", ".db"}:
        with sqlite3.connect(path) as connection:
            tables = pd.read_sql_query(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name",
                connection,
            )
            available = [str(name) for name in tables["name"].tolist()]
            if not available:
                fail(f"SQLite source has no user tables: {path}")
            chosen = table or available[0]
            if chosen not in available:
                fail(f"SQLite table {chosen!r} not found; available tables: {available}")
            query = f"SELECT * FROM {quote_identifier(chosen)}"
            frame = pd.read_sql_query(query, connection)
            metadata.update({"table": chosen, "query": query, "available_tables": available})
        return frame, metadata
    if suffix in {".csv", ".tsv", ".txt"}:
        separator = "\t" if suffix == ".tsv" else None
        frame = pd.read_csv(path, sep=separator, engine="python")
        return frame, metadata
    if suffix == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("data"), list):
            raw = raw["data"]
        frame = pd.DataFrame(raw)
        return frame, metadata
    if suffix in {".parquet", ".feather"}:
        reader = getattr(pd, f"read_{suffix.lstrip('.')}")
        return reader(path), metadata
    fail(f"unsupported tabular input format: {suffix or path.name}")


def finite_mask(series, np, pd):
    numeric = pd.to_numeric(series, errors="coerce")
    return numeric.notna() & np.isfinite(numeric.to_numpy())


def looks_like_datetime(name: str) -> bool:
    return bool(re.search(r"date|time|timestamp|year|month|day", name, flags=re.I))


def infer_roles(frame, requested: dict[str, str | None], chart: str, pd):
    columns = [str(column) for column in frame.columns]
    if not columns:
        fail("input table has no columns")
    missing_requested = [name for name in requested.values() if name and name not in columns]
    if missing_requested:
        fail(f"requested columns are absent: {missing_requested}; available: {columns}")

    numeric = [
        column
        for column in columns
        if pd.api.types.is_numeric_dtype(frame[column])
        and not pd.api.types.is_bool_dtype(frame[column])
    ]
    datetime_like = []
    for column in columns:
        if pd.api.types.is_datetime64_any_dtype(frame[column]) or looks_like_datetime(column):
            parsed = pd.to_datetime(frame[column], errors="coerce")
            if parsed.notna().sum() >= max(2, int(len(frame) * 0.6)):
                datetime_like.append(column)
    categorical = [
        column
        for column in columns
        if column not in numeric and column not in datetime_like
    ]

    x = requested.get("x")
    y = requested.get("y")
    group = requested.get("group")
    selected_chart = chart
    if selected_chart == "auto":
        if (x in datetime_like if x else False) and (y in numeric if y else bool(numeric)):
            selected_chart = "time"
        elif len(numeric) >= 2:
            selected_chart = "scatter"
        elif numeric and categorical:
            selected_chart = "category"
        elif numeric:
            selected_chart = "distribution"
        else:
            fail("could not infer a numeric field for a scientific figure")

    if selected_chart == "time":
        x = x or (datetime_like[0] if datetime_like else None)
        y = y or (numeric[0] if numeric else None)
        if x is None or y is None:
            fail("time chart needs an ordered time field and a numeric outcome")
    elif selected_chart == "scatter":
        x = x or (numeric[0] if numeric else None)
        y = y or (numeric[1] if len(numeric) > 1 else None)
        if x is None or y is None:
            fail("scatter needs two numeric fields")
    elif selected_chart == "category":
        group = group or (categorical[0] if categorical else None)
        y = y or (numeric[0] if numeric else None)
        if group is None or y is None:
            fail("category chart needs a grouping field and a numeric outcome")
    elif selected_chart == "distribution":
        y = y or (numeric[0] if numeric else None)
        if y is None:
            fail("distribution needs a numeric field")
        x = None
    else:
        fail(f"unknown chart type: {selected_chart}")

    if group and group not in columns:
        fail(f"group column is absent: {group}")
    if x and x not in columns:
        fail(f"x column is absent: {x}")
    if y and y not in columns:
        fail(f"y column is absent: {y}")
    return {"chart": selected_chart, "x": x, "y": y, "group": group}


def audit_and_clean(frame, roles, np, pd):
    source = frame.copy()
    source["_source_row"] = list(range(1, len(source) + 1))
    selected = [column for column in (roles.get("x"), roles.get("y"), roles.get("group")) if column]
    selected = list(dict.fromkeys(selected))
    coercions: list[dict[str, Any]] = []
    for column in selected:
        if column == roles.get("group"):
            continue
        if not pd.api.types.is_numeric_dtype(source[column]) and column != roles.get("x"):
            before = source[column].notna().sum()
            converted = pd.to_numeric(source[column], errors="coerce")
            after = converted.notna().sum()
            if after != before or not pd.api.types.is_numeric_dtype(source[column]):
                source[column] = converted
                coercions.append({"column": column, "non_null_before": int(before), "numeric_after": int(after)})
        elif column in {roles.get("x"), roles.get("y")} and pd.api.types.is_object_dtype(source[column]):
            converted = pd.to_numeric(source[column], errors="coerce")
            if converted.notna().sum() >= source[column].notna().sum() * 0.8:
                source[column] = converted
                coercions.append({"column": column, "non_null_before": int(source[column].notna().sum()), "numeric_after": int(converted.notna().sum())})

    if roles["chart"] == "time" and roles["x"]:
        original = source[roles["x"]]
        source[roles["x"]] = pd.to_datetime(original, errors="coerce")
        coercions.append({"column": roles["x"], "operation": "datetime_parse"})

    audit_rows = []
    for column in selected:
        series = source[column]
        finite = finite_mask(series, np, pd) if column in {roles.get("x"), roles.get("y")} and roles["chart"] != "time" else series.notna()
        non_missing = int(series.notna().sum())
        row: dict[str, Any] = {
            "column": column,
            "role": "x" if column == roles.get("x") else "y" if column == roles.get("y") else "group",
            "dtype": str(series.dtype),
            "unit": "unit not specified",
            "rows": int(len(series)),
            "missing": int(len(series) - non_missing),
            "finite_or_parseable": int(finite.sum()),
            "unique_non_missing": int(series.dropna().nunique()),
        }
        if pd.api.types.is_numeric_dtype(series):
            row.update(
                {
                    "min": json_value(series.min()),
                    "max": json_value(series.max()),
                    "mean": json_value(series.mean()),
                }
            )
        else:
            row["sample_values"] = [str(value) for value in series.dropna().astype(str).drop_duplicates().head(12)]
        audit_rows.append(row)

    valid = pd.Series(True, index=source.index)
    for column in selected:
        valid &= source[column].notna()
        if column in {roles.get("x"), roles.get("y")} and roles["chart"] != "time":
            valid &= finite_mask(source[column], np, pd)
    clean = source.loc[valid].copy()
    missing_rows = int((~valid).sum())
    duplicate_rows = int(clean.duplicated().sum())
    return clean, {
        "selected_columns": selected,
        "audit": audit_rows,
        "rows_raw": int(len(source)),
        "rows_used": int(len(clean)),
        "rows_excluded_for_missing_or_nonfinite": missing_rows,
        "duplicate_rows_retained": duplicate_rows,
        "coercions": coercions,
        "rules": [
            "Source values were not overwritten; derived rows are written separately.",
            "Rows missing a field required by the selected figure were excluded and counted.",
            "Non-finite numeric values were excluded from numeric axes and counted.",
            "Duplicate rows were retained unless the case explicitly specified a key.",
        ],
    }


def numeric_stats(series, pd) -> dict[str, Any]:
    values = pd.to_numeric(series, errors="coerce").dropna()
    count = int(values.count())
    return {
        "n": count,
        "mean": json_value(values.mean()) if count else None,
        "sd": json_value(values.std(ddof=1)) if count > 1 else None,
        "median": json_value(values.median()) if count else None,
        "q1": json_value(values.quantile(0.25)) if count else None,
        "q3": json_value(values.quantile(0.75)) if count else None,
        "min": json_value(values.min()) if count else None,
        "max": json_value(values.max()) if count else None,
    }


def make_summary(clean, roles, pd):
    y = roles.get("y")
    rows: list[dict[str, Any]] = []
    if y:
        overall = numeric_stats(clean[y], pd)
        overall["group"] = "__overall__"
        rows.append(overall)
    group = roles.get("group")
    if group and y:
        for value, subset in clean.groupby(group, sort=False, dropna=False):
            item = numeric_stats(subset[y], pd)
            item["group"] = str(value)
            rows.append(item)
    if roles["chart"] == "time" and roles.get("x") and y:
        rows = []
        group_fields = [roles["x"]] + ([group] if group else [])
        for keys, subset in clean.groupby(group_fields, sort=True, dropna=False):
            if not isinstance(keys, tuple):
                keys = (keys,)
            item = numeric_stats(subset[y], pd)
            item["time"] = str(keys[0])
            if group:
                item["group"] = str(keys[1])
            rows.append(item)
    return rows


def label_with_unit(label: str | None, unit: str | None) -> str:
    if not label:
        return ""
    if unit and unit != "unit not specified":
        return f"{label} ({unit})"
    return f"{label} (unit not specified)"


def load_palette(script_path: Path) -> list[dict[str, str]]:
    resource = script_path.parent.parent / "resources" / "palette.json"
    try:
        payload = json.loads(resource.read_text(encoding="utf-8"))
        return payload["categorical"]
    except Exception:
        return [
            {"name": "blue", "hex": "#0072B2", "marker": "o", "line": "-"},
            {"name": "orange", "hex": "#E69F00", "marker": "s", "line": "--"},
            {"name": "green", "hex": "#009E73", "marker": "^", "line": "-."},
            {"name": "vermilion", "hex": "#D55E00", "marker": "D", "line": ":"},
        ]


def render(args) -> Path:
    matplotlib, mdates, plt, np, pd, font_manager, FT2Font = load_scientific_stack()
    source_path = Path(args.input).expanduser().resolve()
    out_dir = Path(args.output).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    frame, source_meta = read_table(source_path, args.table, pd)
    roles = infer_roles(
        frame,
        {"x": args.x, "y": args.y, "group": args.group},
        args.chart,
        pd,
    )
    font = choose_font(font_manager, FT2Font, requires_cjk_labels(frame, roles, args))
    clean, cleaning = audit_and_clean(frame, roles, np, pd)
    if clean.empty:
        fail("no rows remain after explicit missing/non-finite filtering")

    summary = make_summary(clean, roles, pd)
    palette = load_palette(Path(__file__).resolve())
    palette_by_index = [item["hex"] for item in palette]
    plt.rcParams.update(
        {
            "font.family": font["name"],
            "axes.unicode_minus": False,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.edgecolor": "#333333",
            "axes.labelcolor": "#222222",
            "xtick.color": "#333333",
            "ytick.color": "#333333",
        }
    )
    fig, ax = plt.subplots(figsize=(7.2, 4.8), constrained_layout=True)
    chart = roles["chart"]
    x = roles.get("x")
    y = roles.get("y")
    group = roles.get("group")
    encoding: dict[str, Any] = {
        "x": x,
        "y": y,
        "group": group,
        "color_palette": palette,
        "position_is_primary_encoding": True,
    }
    warnings: list[str] = []

    if chart == "distribution":
        values = pd.to_numeric(clean[y], errors="coerce").dropna().to_numpy()
        bins = int(max(5, min(30, round(math.sqrt(len(values))))))
        ax.hist(values, bins=bins, color=palette_by_index[0], alpha=0.85, edgecolor="white")
        median = float(np.median(values))
        ax.axvline(median, color="#222222", linestyle="--", linewidth=1.3, label=f"median = {median:.3g}")
        ax.legend(frameon=False)
        ax.set_xlabel(label_with_unit(args.x_label or y, args.unit))
        ax.set_ylabel("Count")
        encoding.update({"mark": "histogram", "bin_rule": "sqrt, bounded to 5-30", "reference": "median"})
    elif chart == "scatter":
        x_values = pd.to_numeric(clean[x], errors="coerce")
        y_values = pd.to_numeric(clean[y], errors="coerce")
        groups: list[tuple[str, Any]]
        if group:
            groups = [(str(value), subset) for value, subset in clean.groupby(group, sort=False, dropna=False)]
        else:
            groups = [("all observations", clean)]
        if len(groups) > len(palette):
            warnings.append("More groups than palette entries; color/marker styles repeat.")
        for index, (name, subset) in enumerate(groups):
            color = palette_by_index[index % len(palette_by_index)]
            marker = palette[index % len(palette)]["marker"]
            ax.scatter(
                pd.to_numeric(subset[x], errors="coerce"),
                pd.to_numeric(subset[y], errors="coerce"),
                s=38,
                alpha=0.8,
                color=color,
                marker=marker,
                edgecolors="white",
                linewidths=0.35,
                label=f"{name} (n={len(subset)})",
            )
        if len(groups) > 1 or group:
            ax.legend(frameon=False, title=group or None)
        xv = x_values.to_numpy(dtype=float)
        yv = y_values.to_numpy(dtype=float)
        trend = None
        if len(xv) >= 3 and np.ptp(xv) > 0:
            slope, intercept = np.polyfit(xv, yv, 1)
            predicted = slope * xv + intercept
            residual = float(np.sum((yv - predicted) ** 2))
            total = float(np.sum((yv - np.mean(yv)) ** 2))
            r2 = None if total == 0 else 1 - residual / total
            grid = np.linspace(float(np.min(xv)), float(np.max(xv)), 100)
            ax.plot(grid, slope * grid + intercept, color="#222222", linestyle="--", linewidth=1.15, label="descriptive linear trend")
            trend = {"method": "descriptive ordinary least squares", "slope": slope, "intercept": intercept, "r2": r2}
        else:
            warnings.append("Trend line omitted because fewer than 3 usable points or no x variation.")
        ax.set_xlabel(label_with_unit(args.x_label or x, args.unit))
        ax.set_ylabel(label_with_unit(args.y_label or y, args.unit))
        encoding.update({"mark": "scatter", "trend": trend, "groups": [name for name, _ in groups]})
    elif chart == "category":
        grouped = [(str(value), subset) for value, subset in clean.groupby(group, sort=False, dropna=False)]
        grouped.sort(key=lambda item: float(pd.to_numeric(item[1][y], errors="coerce").median()))
        positions = list(range(1, len(grouped) + 1))
        box_data = [pd.to_numeric(subset[y], errors="coerce").dropna().to_numpy() for _, subset in grouped]
        box = ax.boxplot(box_data, positions=positions, patch_artist=True, widths=0.58, showfliers=True)
        for index, patch in enumerate(box["boxes"]):
            patch.set_facecolor(palette_by_index[index % len(palette_by_index)])
            patch.set_alpha(0.72)
            patch.set_edgecolor("#333333")
        rng = np.random.default_rng(17)
        for index, (name, subset) in enumerate(grouped):
            values = pd.to_numeric(subset[y], errors="coerce").dropna().to_numpy()
            jitter = rng.uniform(-0.09, 0.09, len(values))
            ax.scatter(
                np.full(len(values), positions[index]) + jitter,
                values,
                s=19,
                color="#222222",
                alpha=0.62,
                zorder=3,
                label=name if index == 0 and False else None,
            )
        ax.set_xticks(positions, [name for name, _ in grouped])
        ax.tick_params(axis="x", labelrotation=30)
        ax.set_xlabel(args.x_label or group)
        ax.set_ylabel(label_with_unit(args.y_label or y, args.unit))
        encoding.update({"mark": "boxplot_with_raw_points", "group_order": [name for name, _ in grouped]})
        if any(len(values) < 2 for values in box_data):
            warnings.append("At least one group has n=1; its spread cannot be estimated.")
    elif chart == "time":
        clean[x] = pd.to_datetime(clean[x], errors="coerce")
        grouped = [(str(value), subset) for value, subset in clean.groupby(group, sort=False)] if group else [("all observations", clean)]
        for index, (name, subset) in enumerate(grouped):
            aggregate = subset.groupby(x, sort=True)[y].agg(["mean", "count", "std"]).reset_index()
            color = palette_by_index[index % len(palette_by_index)]
            marker = palette[index % len(palette)]["marker"]
            yerr = aggregate["std"].where(aggregate["count"] > 1)
            ax.errorbar(
                aggregate[x],
                aggregate["mean"],
                yerr=yerr,
                color=color,
                marker=marker,
                linestyle=palette[index % len(palette)]["line"],
                linewidth=1.35,
                markersize=4.5,
                capsize=2.5,
                label=f"{name} (n={len(subset)})",
            )
        if group or len(grouped) > 1:
            ax.legend(frameon=False, title=group or None)
        ax.xaxis.set_major_locator(mdates.AutoDateLocator())
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(ax.xaxis.get_major_locator()))
        ax.set_xlabel(args.x_label or x)
        ax.set_ylabel(label_with_unit(args.y_label or y, args.unit))
        encoding.update({"mark": "time_series_mean_with_sd", "interval": "within-timepoint sample SD when count > 1"})
    else:  # pragma: no cover - infer_roles rejects this
        fail(f"unsupported chart: {chart}")

    ax.grid(axis="y", color="#D9D9D9", linewidth=0.6, alpha=0.8)
    ax.set_axisbelow(True)
    if args.title:
        ax.set_title(args.title, loc="left", fontsize=12, fontweight="bold", pad=10)
    ax.text(
        0.01,
        0.99,
        f"n = {len(clean)}",
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=8.5,
        color="#444444",
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.75, "pad": 2.0},
    )
    if chart in {"scatter", "category", "time"} and len(clean) < 3:
        warnings.append("Fewer than 3 usable observations; interpretation is descriptive only.")

    for extension, extra in (("svg", {}), ("pdf", {}), ("png", {"dpi": args.dpi})):
        fig.savefig(out_dir / f"figure.{extension}", bbox_inches="tight", **extra)
    plt.close(fig)

    figure_data = clean[cleaning["selected_columns"] + ["_source_row"]].copy()
    figure_data.to_csv(out_dir / "figure_data.csv", index=False)
    summary_frame = pd.DataFrame(summary)
    summary_frame.to_csv(out_dir / "summary.csv", index=False)

    timestamp = datetime.now(timezone.utc).isoformat()
    if font["required"] and not font["cjk_glyphs_available"]:
        warnings.append("No local font with verified CJK coverage was found; non-Latin labels may render as missing glyphs.")
    caption = build_caption(args, roles, cleaning, summary, source_meta, warnings)
    (out_dir / "caption.md").write_text(caption, encoding="utf-8")
    try:
        shutil.copyfile(Path(__file__).resolve(), out_dir / "reproduce.py")
    except OSError as exc:
        warnings.append(f"Could not copy renderer source into output: {exc}")
    manifest = {
        "schema_version": "research-figure/1",
        "created_at_utc": timestamp,
        "case_id": args.case_id,
        "source": source_meta,
        "rows": {"raw": len(frame), "used": len(clean)},
        "roles": roles,
        "cleaning": cleaning,
        "statistics": summary,
        "encoding": encoding,
        "font": font,
        "export": {"format": ["svg", "pdf", "png"], "png_dpi": args.dpi, "figure_inches": [7.2, 4.8]},
        "warnings": warnings,
        "outputs": [
            "figure.svg",
            "figure.pdf",
            "figure.png",
            "figure_data.csv",
            "summary.csv",
            "caption.md",
            "reproduce.py",
            "run_manifest.json",
            "quality_report.json",
            "result.json",
        ],
        "command": " ".join(sys.argv),
    }
    write_json(out_dir / "run_manifest.json", manifest)
    write_json(
        out_dir / "quality_report.json",
        {
            "schema_version": "research-figure/quality/1",
            "status": "pending_validation",
            "case_id": args.case_id,
            "checks": [],
            "note": "Run validate_output.py after rendering; this file is intentionally not a claim of validation.",
        },
    )
    write_json(
        out_dir / "result.json",
        {
            "case_id": args.case_id,
            "status": "partial",
            "result": {
                "main_finding": "Figure rendered; interpret only after reviewing the task contract and quality report.",
                "figure": "figure.svg",
                "caption": "caption.md",
                "data_summary": "summary.csv",
            },
            "evidence": {
                "source_files": [source_meta],
                "source_fingerprint": f"sha256:{source_meta['sha256']}",
                "rules": cleaning["rules"],
                "artifacts": manifest["outputs"],
            },
            "quality_checks": [{"name": "renderer_preflight", "status": "pending_validation"}],
            "uncertainty": warnings,
            "change_record": [
                "The source file was read without modification.",
                "Derived rows and summaries were written under the output directory.",
            ],
        },
    )
    return out_dir


def build_caption(args, roles, cleaning, summary, source_meta, warnings) -> str:
    chart = roles["chart"]
    y = roles.get("y") or "the measured variable"
    x = roles.get("x")
    group = roles.get("group")
    if chart == "scatter":
        description = f"Points show {y} versus {x}"
    elif chart == "category":
        description = f"Distributions of {y} are shown by {group}"
    elif chart == "time":
        description = f"The mean of {y} is shown over {x}"
    else:
        description = f"The distribution of {y} is shown"
    lines = [
        "# Figure caption",
        "",
        f"{description}. The source was `{source_meta['path']}` (SHA-256 `{source_meta['sha256']}`). "
        f"The displayed analysis uses {cleaning['rows_used']} of {cleaning['rows_raw']} source rows after "
        "explicit exclusion of rows missing a required plotting field or containing non-finite numeric values.",
        "",
        f"The chart type is **{chart}**. The plotting roles are "
        f"x=`{x or 'not applicable'}`, y=`{y}`, group=`{group or 'not applicable'}`. "
        "Units were not supplied to the renderer unless stated in the task; the axis label therefore reports "
        "`unit not specified` rather than guessing a unit.",
        "",
        "Error bars, when present, are within-timepoint sample standard deviations and are omitted for groups with one observation. "
        "The figure is descriptive; no causal claim or significance test is implied by the renderer.",
        "",
        "Warnings and limitations:",
    ]
    lines.extend(f"- {warning}" for warning in warnings)
    lines.append("")
    lines.append("This caption is generated from the run manifest and must be reviewed against the case data dictionary before publication.")
    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="CSV/TSV/JSON/SQLite/Parquet input path")
    parser.add_argument("--output", required=True, help="case artifact directory")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--chart", choices=["auto", "scatter", "category", "time", "distribution"], default="auto")
    parser.add_argument("--x")
    parser.add_argument("--y")
    parser.add_argument("--group")
    parser.add_argument("--table", help="SQLite table name")
    parser.add_argument("--title")
    parser.add_argument("--x-label")
    parser.add_argument("--y-label")
    parser.add_argument("--unit", default="unit not specified")
    parser.add_argument("--dpi", type=int, default=320)
    return parser.parse_args()


if __name__ == "__main__":
    render(parse_args())

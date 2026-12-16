---
name: research-figure
description: >-
  Build publication-ready scientific figures from the actual case data with
  provenance, chart-selection rules, accessible encodings, reproducible code,
  standalone captions, export checks, and explicit uncertainty handling.
---

# Research Figure: evidence-first scientific visualization

Use this skill whenever the task asks to visualize research data, choose a
chart, make a figure for a paper/report, compare groups, show a distribution,
show a relationship or trend, or export a reproducible scientific graphic.
The skill is deliberately evidence-first: a polished image is not accepted as
complete unless another person can trace its visual elements back to the
observed input values and rerun the rendering.

## Operating contract

The runtime case is authoritative. Before making any claim or selecting a
plot, inspect the actual files supplied with the case:

1. Read `/input/case.json` and the task brief. Preserve `case_id` and inspect
   any `output_contract`, required fields, input constraints, and artifact
   paths. Do not assume that a file label describes its contents.
2. Inventory the available material under `/input` and the resource manifest
   under `/app` or the paths named by the case. Read data dictionaries,
   database schemas, paper tables, and figure requests before computing.
3. Work only on copies or derived tables under `/app/work`. Never modify a
   source file. Record a SHA-256 fingerprint, relative source path, file type,
   table/query name, row count, and the exact columns used.
4. Use `/app/output` for final artifacts. Keep the output small enough for the
   platform, but do not discard evidence that is needed to reproduce a number
   or visual mark.
5. Never fabricate a statistic, dataset value, formal case result, benchmark
   score, missing software state, or source citation. If the requested result
   cannot be established, return `partial`, `blocked`, or `failed` with the
   reason and the next required input.

The skill does not provide precomputed answers for the organizer's cases. It
provides a procedure and reusable scripts; the actual case must be read and
run at evaluation time.

## Required output

For each case, create an artifact directory such as
`/app/output/<case_id>/`. At minimum it should contain:

- `figure.svg`: editable/vector figure for inspection and downstream layout.
- `figure.png`: raster preview exported at at least 300 dpi.
- `figure.pdf`: PDF export when the renderer supports it.
- `figure_data.csv`: the exact cleaned rows or grouped values that drive the
  marks in the figure. For very large inputs, include the deterministic
  aggregation used and its row counts instead of silently sampling.
- `summary.csv`: numeric summaries used for labels, intervals, or error bars.
- `caption.md`: a standalone caption stating the population/data source,
  variables, units, sample size, transformation, uncertainty definition,
  statistical method, and relevant limitations.
- `reproduce.py`: executable rendering code or a faithful copy of the code
  used to make the figure, with its command recorded in the manifest.
- `run_manifest.json`: input fingerprint, data dictionary, cleaning rules,
  chart choice, encoding map, statistics, output files, versions, and warnings.
- `quality_report.json`: machine-checkable pass/warn/fail checks.
- `result.json`: the structured case result required by the original
  `output_contract`, including `case_id`, status, findings, evidence,
  uncertainty, and change records.

If the original `case.json` contains an `output_contract`, copy/extend that
contract instead of replacing it. Keep every required original field and put
the figure-specific result in the contract's designated result/artifact field.
If no contract is present, use this fallback shape and state that it was used:

```json
{
  "case_id": "<actual case id>",
  "status": "completed|partial|blocked|failed",
  "result": {
    "main_finding": "Evidence-backed finding, or an honest limitation.",
    "figure": "<relative path>",
    "caption": "<relative path>",
    "data_summary": "<relative path>"
  },
  "evidence": {
    "source_files": [],
    "source_fingerprint": "sha256:<hash>",
    "rules": [],
    "artifacts": []
  },
  "quality_checks": [],
  "uncertainty": [],
  "change_record": []
}
```

Relative paths in JSON are relative to the case artifact directory. Use
`status: partial` when a usable artifact exists but a requested element is
unavailable; use `blocked` when no honest result can be made without missing
input; use `failed` only when execution failed after the input was available.

## End-to-end procedure

### 1. Parse the request and data contract

Write down, before plotting:

- the case identifier and the question the reader must answer;
- the observational unit and whether rows are independent, repeated, or
  aggregated;
- the outcome, predictor, grouping, time, and facet variables;
- the expected units and whether a transform (log, standardization, percent)
  is scientifically justified;
- the requested comparison, uncertainty, statistical annotation, target
  journal/report size, and required file formats.

If a variable's unit or semantic role is not provided by the data dictionary,
write `unit not specified` rather than infer one from a column name. Do not
present a row number as a sample size when rows are already aggregates.

Load tables with the least-assumptive reader available. For CSV/TSV/JSON use
the provided scientific Python environment. For SQLite, inspect
`sqlite_master`, column declarations, row counts, NULL counts, and a bounded
preview before writing a query. Keep the SQL or file-reading command in the
manifest. For a PDF or paper, read the actual supplied document and cite the
page/table/figure location; do not rely on a pre-extracted answer layer.

### 2. Audit and clean without silent changes

Create a data audit table containing, for every used field: source name,
semantic role, dtype, unit, missing count/percentage, finite count, unique
count, and a representative range or category list. Also report total rows,
duplicate rows, and rows removed by each rule.

Default rules:

- preserve the raw source values;
- parse numeric/date fields with explicit coercion and log every coercion;
- treat `NaN`, `Inf`, empty strings, and recognized missing sentinels as
  missing only after documenting the mapping;
- do not remove an extreme value merely because it looks surprising; flag it
  and retain it unless the task or a documented domain rule says otherwise;
- use complete-case filtering only for the variables needed by the selected
  figure, and report the before/after counts;
- do not impute without a scientific reason and an explicit method;
- detect duplicate observational keys. Deduplicate only with a stated key and
  deterministic rule; otherwise retain rows and state that duplicates remain;
- do not aggregate repeated measurements until the unit of analysis is clear.

If a requested column is absent, stop the affected analysis and return a
structured limitation. Do not substitute a similarly named field without
recording the mapping and why it is valid.

### 3. Select a chart from the data structure

Choose the simplest chart that answers the stated question. Record the chosen
chart, alternatives considered, and why the alternatives were rejected.

| Data/question | Default chart | Important guardrail |
|---|---|---|
| One continuous variable, distribution | histogram plus ECDF or box/violin | state bin rule; do not imply a parametric distribution |
| Category versus continuous outcome | point/box/violin with raw observations | show `n`; use mean +/- SD/CI only when defined |
| Numeric versus numeric relationship | scatter, optionally with a declared trend | label correlation method and `n`; do not imply causation |
| Ordered time versus outcome | line/points, with aggregation and interval if needed | connect only ordered observations; do not interpolate gaps silently |
| Exhaustive composition | 100% stacked bar or dot plot | verify parts sum to 100%; avoid pies for comparisons |
| Many numeric variables | small multiples or a heatmap | state scaling/standardization and preserve variable order |
| Spatial/field data | map or raster/contour only with a real coordinate/scale | include units, extent, projection, and a scale bar when applicable |

Prefer position and length over area and angle. Do not use a dual axis unless
the task explicitly requires it and both scales are unmistakably labeled. Use
a log axis only for positive values, label it `log10` or the actual base, and
explain the transform in the caption. Never truncate a baseline for bars or
proportions. If categories exceed the available width, use small multiples,
horizontal ordering, or an explicitly documented top-k/other rule; never
silently drop categories.

### 4. Apply a stable visual grammar

Use the reusable palette at `resources/palette.json` unless the case requires a
scientifically meaningful scale. The default categorical colors are
Okabe-Ito-like, supplemented by marker shape or line style when color alone
would be insufficient. Use a sequential light-to-dark scale for ordered values
and a centered diverging scale only when zero or another meaningful midpoint
exists. Never use rainbow or red/green-only encodings.

Required figure checks:

- axis labels include the variable and unit, or explicitly say `unit not
  specified`;
- the legend maps every series and reports the order; group counts are shown
  when they matter;
- error bars say whether they are SD, SE, a confidence interval, or a
  bootstrap interval. Do not draw an error bar for `n=1`;
- annotations and significance symbols are generated from recorded values and
  have a method/threshold in the caption; use `not tested` when no test is
  justified;
- panels have stable order and labels when faceting is used;
- grid lines are subordinate, white space is adequate, and the minimum text
  remains readable at the target width;
- the same figure is checked in color and grayscale. If groups merge in
  grayscale, add marker/line encodings or revise the palette;
- use a font available in the runtime and record the selected font plus any
  fallback. Do not claim embedding if it was not verified;
- export SVG (or PDF) and a PNG with explicit DPI and physical dimensions.

The reusable renderer in `scripts/render_figure.py` is a safe starting point
for tabular cases. It infers a conservative chart only when the case does not
specify one; pass explicit `--x`, `--y`, `--group`, and `--chart` when the data
dictionary or task makes those roles clear. Extend the generated code for
specialized scientific plots, but keep the same manifest and checks.

### 5. Quantify and describe, without overclaiming

Use statistics appropriate to the data and task. Report exact `n` after all
filters, summary values, and the uncertainty method. A descriptive figure is
not a hypothesis test; do not attach significance stars or causal language
unless the task provides a valid design and the method is actually run.

Use the following minimum reporting language when applicable:

- mean with SD/SE/CI: define the denominator and interval method;
- median with IQR: define the quartile convention when it affects results;
- correlation: name Pearson/Spearman/other, report `n`, and state that
  correlation is not causation;
- regression/trend: report the fitted form, variables' units/transforms, and
  whether the line is descriptive or inferential;
- missingness/quality: list the counts and whether missingness may bias the
  displayed comparison.

The caption must be understandable without the body text. Keep the main
finding close to what the visible geometry supports, and put caveats in
`uncertainty` and `limitations` rather than hiding them.

### 6. Execute and validate

For a normal tabular case, run a command like:

```bash
python /skills/weekly-skill/scripts/render_figure.py \
  --input /input/data/table.csv \
  --output /app/output/<case_id> \
  --case-id <case_id> \
  --x <predictor> --y <outcome> --group <group> \
  --chart scatter --title "<descriptive title>"

python /skills/weekly-skill/scripts/validate_output.py \
  --output /app/output/<case_id> --case-id <case_id>
```

For non-tabular inputs, use the same artifact names and manifest fields while
using the appropriate parser. Run the code twice when practical and compare
the manifest hashes and key summary values. Inspect the figure itself, not
only the exit code. Confirm that the number of plotted observations or groups
matches `figure_data.csv`, that axis limits contain the data, and that labels
are not clipped. A failed quality check must be fixed or carried as an
explicit warning; never delete a warning to obtain a green report.

The local smoke test is:

```bash
python submission/scripts/self_test.py
```

It creates only synthetic temporary data and is not a substitute for running
the official cases. It exercises relationship, grouped comparison, missing
values, a Chinese column label, and a time-series example.

### 7. Write the structured result

At the end, write `result.json` after all files have been produced. It must
include:

- the original `case_id` and exact runtime status;
- a concise evidence-backed finding, or a limitation if no finding is valid;
- relative paths to the figure, code, caption, cleaned data, summary, and QA;
- source locations and fingerprints;
- cleaning/selection/encoding/statistical rules;
- quality-check statuses and warnings;
- uncertainty, missingness, unsupported requests, and any human confirmation
  still needed;
- a change record explaining what was derived from the source and what was
  not changed.

If writing the contract-shaped result is impossible because the case is
malformed, still write a small `result.json` with `status: blocked` and the
actual error, and preserve the inspection log. A clear partial result is
preferable to a complete-looking fabricated result.

## Reusable resources

- `resources/palette.json`: accessible categorical and grayscale-safe colors.
- `resources/result_template.json`: fallback result shape; always prefer the
  case's original contract when one exists.
- `scripts/render_figure.py`: dependency-light renderer for CSV/TSV/JSON and
  SQLite tabular inputs; emits reproducibility artifacts.
- `scripts/validate_output.py`: structural, provenance, export, and basic
  data-to-figure checks.
- `scripts/self_test.py`: local synthetic smoke test only.
- `examples/example_input.csv`: a tiny synthetic example, not an official
  case or a prepared answer.

## Limits and failure handling

This skill does not infer experimental design, invent units, perform image
post-processing, or replace expert review of a scientific claim. It cannot
make an absent dataset available. If a source is unreadable, a font is
missing, a database query is denied, a requested format cannot be exported, or
the task asks for a test that the data cannot support, record the failure in
the manifest and `result.json`, return the best honest partial artifact, and
state what must be supplied or reviewed next.


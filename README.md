# Research Figure

An evidence-first visualization skill for reproducible scientific figures.
It turns the real case input into a figure, a standalone caption, the exact
data/summary behind the marks, rerunnable code, and machine-readable quality
evidence. It is designed for Agent use and does not contain prepared answers
for benchmark cases.

## What it solves

Scientific plotting often fails before the image is drawn: a field is used with
the wrong semantic role, missing values disappear without a record, an error
bar has no definition, a categorical comparison is encoded as area, or the
export cannot be checked later. This skill makes those decisions explicit and
keeps the data-to-figure chain inspectable.

## Use

The runtime installs `SKILL.md` under `/skills/weekly-skill`. The Agent should
read `/input/case.json` and the supplied material, then use the bundled
renderer for ordinary tables or extend it for a specialized plot. A normal
tabular invocation is:

```bash
python /skills/weekly-skill/scripts/render_figure.py \
  --input /input/data/table.csv \
  --output /app/output/<case_id> \
  --case-id <case_id> \
  --x predictor --y outcome --group condition --chart scatter

python /skills/weekly-skill/scripts/validate_output.py \
  --output /app/output/<case_id> --case-id <case_id>
```

The actual input, data dictionary, task contract, and scientific context take
precedence over this example. Do not substitute the synthetic example for a
fixed evaluation case.

## Outputs

Each case should contain SVG/PDF/PNG exports, `figure_data.csv`, `summary.csv`,
`caption.md`, `reproduce.py`, `run_manifest.json`, `quality_report.json`, and a
contract-compatible `result.json`. The manifest records the source fingerprint,
cleaning rules, variable roles, chart choice, encodings, statistics, versions,
and warnings. `result.json` preserves the original `case_id` and all required
`output_contract` fields when the case provides one.

## Design guarantees

- chart selection follows data structure and the question rather than a
  decorative default;
- missing values, duplicates, type coercions, transforms, and exclusions are
  recorded;
- position/length encodings are preferred, with color plus shape/line style
  when accessibility requires redundancy;
- axes include units or say when the unit is not specified;
- intervals and error bars state their meaning and are not drawn for `n=1`;
- SVG/PDF and 300 dpi PNG exports are checked for presence, dimensions,
  readable labels, grayscale separation, and data-to-figure consistency;
- failures become explicit `partial`, `blocked`, or `failed` results instead
  of silent substitutions.

## Local smoke test

From the repository root:

```bash
python submission/scripts/self_test.py
```

This uses temporary synthetic data only. It does not claim to reproduce the
organizer's official cases or scores.

## Scope

The skill supports common tabular scientific figures and provides a contract
for specialized renderers. It does not infer experimental design, invent
units, manufacture statistical significance, or replace expert review of a
scientific conclusion.


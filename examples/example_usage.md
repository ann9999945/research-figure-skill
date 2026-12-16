# Synthetic example only

This is a six-row synthetic table used to exercise the local renderer. It is
not one of the organizer's fixed cases and must not be described as benchmark
evidence.

```bash
python submission/scripts/render_figure.py \
  --input submission/examples/example_input.csv \
  --output /tmp/research-figure-example \
  --case-id synthetic-example \
  --x dose_mg --y response --group condition \
  --chart scatter --title "Synthetic response by dose"

python submission/scripts/validate_output.py \
  --output /tmp/research-figure-example --case-id synthetic-example
```


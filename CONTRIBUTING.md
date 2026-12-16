# Contributing

Keep changes evidence-first and reproducible. New plotting behavior should:

1. preserve the actual source values and record any derived filtering;
2. include a focused synthetic smoke test, without embedding official case
   answers;
3. keep SVG/PDF/PNG export and `result.json` validation working;
4. document any new statistical or visual-encoding rule in `SKILL.md`.

Run the local checks from the repository root:

```bash
python submission/scripts/self_test.py
python -m py_compile submission/scripts/*.py
```

Do not commit credentials, private data, generated benchmark answers, or
binary outputs from official cases.

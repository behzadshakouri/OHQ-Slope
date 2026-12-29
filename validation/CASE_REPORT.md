# `validation.case_report` usage

Shared normalized-history case report: score an existing completed run
(`validation.external_cases`/`validation.reference_history` output, i.e. a
folder with `manifest.json`+`history.csv`) against an observation variant,
then export a report, a scores table and per-quantity plots. See the
module's own docstring for the full design rationale; this is the CLI
cheat-sheet.

## Two usage shapes

**Within-run (calibration/fit diagnostic):** compare a fitted model variant
against the same run's own `observations` variant. Label this
`calibration` or `numerical_agreement`, never `reproduction` -- a fitted
parameter compared to the data it was fit to is a goodness-of-fit question,
not a reproduction-of-a-known-result question.

```bash
python -m validation.case_report \
  --run /path/to/completed_run \
  --output /path/to/new/report_dir \
  --model-variant full --observation-variant observations \
  --label calibration
```

**Cross-run (implementation reproduction):** compare two *different*
completed backends of the *same* `case_id` (e.g. a native wrapper's own
execution vs a directly-imported shipped reference) using matching variant
names on both sides. This is the actual `reproduction` sense.

```bash
python -m validation.case_report \
  --run /path/to/wrapped_run --reference /path/to/shipped_run \
  --output /path/to/new/report_dir \
  --model-variant full --observation-variant full \
  --label reproduction
```

## Per-quantity variants

Pressure and factor_of_safety need not share a variant name -- pass
`quantity=variant` pairs (comma-separated) instead of one name, e.g. to use
pore_pressure's true signed variant while FS uses its plain one:

```bash
--model-variant "pore_pressure=full_raw,factor_of_safety=full"
```

A plain string requests every quantity present in `--run`; a per-quantity
mapping requests exactly the quantities it names. Either way a requested
quantity missing from the other side raises an explicit error -- it is never
silently dropped.

## Other flags

- `--after-h` / `--through-h`: window bounds, same contract as
  `reference_history.compare` (after exclusive, through inclusive).
- `--locations P2,P3`: restricts which locations are **plotted**; never
  changes which locations are scored (`scores_by_location.csv`/`report.json`
  always cover every location compare() found).
- `--label`: one of `reproduction` / `calibration` / `numerical_agreement`.
  `physical_validation` is not an accepted value -- this tool cannot be used
  to claim it.

## Output

`report.json` (full provenance: case_id, backend, source paths, history
hashes, the exact per-quantity variant pair used, and the score), `report.md`
(human summary), `scores_by_location.csv` (flat table, every location/
quantity), `plot_<quantity>.png` (one subplot per plotted location, model vs
observation series, correct units). The output directory must not already
exist and must not overlap `--run`/`--reference` -- it always fails before
writing anything rather than partially overwriting a prior report.

## Optional XLSX export (`--xlsx`)

Add `--xlsx` to also write `report.xlsx` alongside the outputs above --
opt-in, additive, and built only from the already-validated report/rows
(no refit, no new metric). Five sheets: **Provenance** (schema, label,
case_id, backend, run/reference paths and hashes, the window, the chosen
per-quantity variants), **Histories** (long-form run+reference rows for
exactly the chosen variants, filtered to the same `--after-h`/`--through-h`
window as the scores -- a windowed report's workbook never shows rows
outside what was actually scored), **Scores by location**, **Pooled
scores**, and **Limits** (the label/metric-scope/sign-convention caveats as
plain text). Every text cell is guarded against spreadsheet formula
injection (a leading apostrophe is added if the value would start with
`=+-@`/tab/CR); numeric cells, negative pressures included, are never
touched.

`openpyxl` is an **optional** dependency: plain (non-`--xlsx`) reporting
works without it. Only `--xlsx`/`xlsx=True` imports it, and only after the
run/reference have already loaded and scored successfully -- so a missing
`openpyxl` with `--xlsx` requested fails with a clear error and creates no
output directory at all, rather than a partial one.

```bash
python -m validation.case_report \
  --run /path/to/wrapped_run --reference /path/to/shipped_run \
  --output /path/to/new/report_dir \
  --model-variant full --observation-variant full \
  --label reproduction --xlsx
```

## Tests

`tests/test_case_report.py` -- includes a numerical oracle test
(`test_matches_codex_supplied_oracle`), sign-preservation, per-quantity
variant selection, every guard (overlap, empty identity, missing-quantity
rejection, output overwrite) and a plot-vs-score location-filter check. The
workbook is covered separately: a real roundtrip through `openpyxl.
load_workbook` (exact values, including negative pressure, and no input
mutation), the formula-injection guard, explicit per-quantity variant
selection reflected in the Histories sheet, the after/through window applied
identically to Histories on both sides, and the optional-dependency
behavior (default reporting unaffected by a simulated missing `openpyxl`;
`--xlsx` with it missing fails before any output is created).

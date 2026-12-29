# validation.a1_calibration_objective: A1 parameter decode + pressure objective

Reproduces, in this project's own architecture, the parameter decode and
pooled P2-P5 pressure-RMSE objective that the delivered `calibrate_A1.py`
computes inside its `score(u, tend)`. Evaluates only against an already-
completed, hash-verified archived history (`ArchivedHistoryBackend`); no
forward solve, no CMA-ES optimizer, no `*.pkl` checkpoint. See the module
docstring's "Scope" section for exactly what is and is not built.

```bash
python3 -m validation.a1_calibration_objective \
  --config /path/to/task.json \
  --output /path/to/review/a1_audit
```

`task.json`:

```json
{
  "case_id": "xu2022_a1_rainfall",
  "run": "/path/to/a1_wrapped",
  "model_variant": "full_raw",
  "through_h_inclusive": 26,
  "candidate_u": [0.56, 0.56, 0.95, 0.86, 0.36, 0.22, 0.53, 0.69]
}
```

`model_variant` must be `full_raw` or `split_raw` -- the only two variants
this run's own `source_snapshot/params_A1.json` binds to (`'full'`/`'split'`
respectively). `candidate_u` must decode (via the source's own `par(u)`) to
parameters matching that bound snapshot to within a few ULPs -- this is a
fixed parameter-audit replay of one already-completed run, not a candidate-
specific solve, and a mismatched candidate is refused rather than silently
scored against the old history as if freshly computed for it.

Optionally, `task.json` may also declare `parameter_provenance`
(`{"source_file": "params_A1.json", "sha256": "...", "variant": "full"}`)
and/or `candidate_parameters` (a `decode_parameters()`-shaped dict) asserting
what the caller believes the binding/decode to be; if given, either is
checked against the actual values and the run is refused on any mismatch,
rather than the declaration being silently ignored. Neither is required.

Writes `report.json`: decoded parameters, the pooled clipped-pressure RMSE
used as the loss (`pooled_rmse_kPa`), the boundary penalty, the composed
`loss`, the actual `parameter_snapshot` (path/hash/variant) the run was
bound to, and a SEPARATE `raw_signed_pressure_diagnostic` -- the same
comparison on the original, unclipped model pressure, reported for
reference only and never used as or confused with the loss. Output must be
disjoint from both the run folder named in `--config` and the `--config`
file itself.

Tests: `tests/test_a1_calibration_objective.py`.

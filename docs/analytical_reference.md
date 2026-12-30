# Supplemental analytical reference loader

`validation.analytical_reference` provides a shared, solver-free loader for the
published `paper_analytical_0_26` curve. Its descriptor uses the existing catalog
schema `ohq-slope.a1-supplemental-reference.v1` with exactly these fields:

```json
{
  "schema": "ohq-slope.a1-supplemental-reference.v1",
  "purpose": "paper_analytical_0_26",
  "case_id": "xu2022_a1_rainfall",
  "source_path": "/operator/registered/reference.csv",
  "expected_sha256": "<64 lowercase hex digits from the registered source>",
  "units": {"time": "hours", "value": "dimensionless_fs"},
  "label": "Published analytical FS reference"
}
```

The path and digest above are placeholders, not a runnable catalog entry. The
scientific case identity is independent of an operator's case/run selector IDs.

```python
from validation.analytical_reference import load_reference

normalized_descriptor, curve = load_reference(descriptor, scientific_case_id)
```

The loader returns a detached, normalized descriptor and an immutable curve
containing the actual digest, source path, times and FS values. It reads the source
once, then verifies the expected digest and parses those same bytes. It rejects
wrong schema, purpose, case or units, an unexpected field, a bad digest, a missing
source, nonfinite values, duplicate or reversed times, and fewer than two samples.
It performs no interpolation, scoring, simulation or modification of source data.

Keep the normalized descriptor, including its expected digest, in submitted job
identity and provenance. Revalidate it at execution; replacing a file and updating
the live catalog must not silently replace a queued job's reference. The standalone
FS parser already reuses this module's one-read CSV parser. Full descriptor wiring
through the shared workflow, catalog and job queue remains in progress; the
path-only diagnostic interface itself does not establish an expected digest.

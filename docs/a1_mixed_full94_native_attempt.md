# Full94 native generic Full-Jacobian probe: diagnosed failure, root cause found

### N3g12c full94 native Jacobian attempt — failed as predeclared, root cause diagnosed, 24 December 2026

**Third sub-step of gate 3.** This is a genuine, preserved failure, not a
numerical-tolerance miss: `relative_matrix_error=1` (the native Full matrix
and the independent `expected.txt` disagree by exactly the full scale of the
largest expected entry), while the two cheap sanity checks both matched to
near machine precision (`initial_storage_error_m3≈9e-13`,
`initial_head_error_m≈1.3e-15`) and `rigid_unknowns==52` exactly (12 caps +
40 heads), confirming the compile, the state construction, and the
rigid-coordinate accounting were all correct.

**Root cause.** `hydrology/a1_mixed_full94_element.py` (a generic
uniform-pressure full94 extension of the already-qualified
`hydrology.a1_scaled_element.render`, parallel to `hydrology/a1_mixed_full94.py`'s
extension of `a1_scaled_source.render`) appended the new `A1 Mixed Head` /
`A1 Mixed Probe` coordinates correctly, but kept the 40 soil nodes as the
*original* `A1 Element Node {i}` / `A1 Scaled Reference Soil` block type.
Re-reading `docs/design/mixed_pressure_water.md`'s own text -- "The soil's
head reads `aux_head.v`" -- and the `A1 Mixed Water` block type definition in
`components/a1_mixed_pressure_water.json` confirms: the soil block's own
`pressure_head` field must literally be the expression `aux_head.v` (reading
the probe), replacing the *original* block type's own inverse-VG-derived
head entirely. `A1 Mixed Water` is exactly this replacement type, already
used correctly by the small-scale, already-qualified pair model
(`hydrology/a1_mixed_pair.render`, phases 61-67) -- but neither full94
renderer used it. Without that substitution, the soil nodes' flux/
conductivity computation never reads the new head coordinate: the native
Full Jacobian has zero soil-row/head-column coupling, while the supplied
analytic `expected.txt` (built per the design doc's own stated equations,
and independently verified offline in phase69) correctly has a large
nonzero `(ell/mu)*J_h` block there. Hence `error == scale` exactly at that
block -- a missing-contribution pattern, not a rounding error.

The offline analytic block-Jacobian derivation from phase69
(`scripts/a1_mixed_full94_jacobian.py`) is **not** invalidated by this: it
correctly implements the design doc's stated equations for a node whose
flux is driven by the auxiliary head, independent of which native block
type supplies that physical behavior. Only the renderer's choice of native
node block type was wrong.

The fresh-compile infrastructure (`scripts/a1_mixed_full94_native_jacobian.py`'s
`build_current`, pinned to the current candidate commit `15f2cd3` -- one
reviewed commit ahead of the stale `d6dc823` pin hardcoded in
`scripts/a1_water_jacobian.py`'s own `build_harness`, using the persistent
qmake build directory `OHQ-water-state-tolerance-build` already generated
for that commit) worked correctly and is reusable as-is.

Complete failed-run evidence (binary, build/native logs, `matrix.txt`,
`expected.txt`, `provenance.json`, `summary.json`) is preserved under
Dropbox `Progress/70_A1_Mixed_Full94_Native_Diagnosis_2026-12-24/failed/`.

Next: rewrite the full94 node layer to create `A1 Mixed Water` blocks (not
`A1 Element Node`/`A1 Scaled Reference Soil`) for all 40 soil nodes, reusing
the existing per-edge `A1 Element Edge {e}` link templates and rain/cap
wiring unchanged (confirmed generic over block name, not block type, in
`hydrology/a1_element_native.py`), keep the existing `A1 Mixed Head`/
`A1 Mixed Probe` wiring (already correct), and rerun this exact native
comparison -- the `expected.txt` construction and phase69's offline analytic
math remain valid and reusable as-is; only the renderer's node block type
needs to change. Source-initial/full-duration/spatial/N2d/second-fit/
observations/mechanics/FS gates remain open; supervisor active. No push,
no manuscript/production-pin change.

Software (preserved, reusable): `scripts/a1_mixed_full94_native_jacobian.py`,
`hydrology/a1_mixed_full94_element.py`.

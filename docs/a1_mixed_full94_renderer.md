# Full94 mixed pressure-head renderer: structural check only

### N3g12 full94 renderer and offline structural check — passed, 24 December 2026

**This is the first sub-step of gate 3** from
[the mixed pressure-water design](design/mixed_pressure_water.md) ("Only then
predeclare a full94-unknown static critical-state matrix/control"). It
identifies and extends the correct real-node base profile, builds the
94-unknown renderer, and verifies the rendered text structurally. **It does
not run anything natively** and makes no Full-Jacobian, native-sample-
equivalence or physical-inventory claim.

The qualified 54-unknown `hydrology.a1_scaled_source.render` profile (real
40-node registered mesh, nodal rain, 12 inactive cap controllers, eta=X/mu
coordinates, used in N3g11c) is the correct base: its per-node type is
`A1 Scaled Reference Soil` + per-node `tri_mean_*` fields, with an explicit
`water_scale=MU` field on each `Node{i}` block. This is exactly the type
family that `A1 Mixed Head`/`A1 Mixed Probe` were built against (confirmed
by `reuse_proof()`'s exact field comparison against `A1 Scaled Reference
Soil`), unlike the plain `A1 Element Node {i}` type used by the ordinary
(non-scaled) N3g10 series, which has no `water_scale` field and is not
directly compatible with the existing Mixed Head/Probe retention-row
expression.

`hydrology.a1_mixed_full94.render` calls the unchanged `a1_scaled_source.render`
to get the base model, then appends one `A1 Mixed Head{i}` block (reusing each
node's own real material constants, lumped volume, and actual initial head)
plus one zero-flow `A1 Mixed Probe{i}` link (`from=Node{i}`, `to=Head{i}`) per
soil node, growing 54 unknowns to 94, matching the design doc's "A1's40-node
model grows from54 to94 unknowns" literally.

`scripts.a1_mixed_full94_render` runs both the unextended baseline and the
extended renderer offline (no native execution) and checks: exactly 40 unique
Head blocks, 40 unique Probe links, each Probe uniquely wired `Node{i}->Head{i}`,
no probe name collides with an existing link name on that node (so native
`.v` quantity averaging cannot be perturbed), and the extended text is
byte-identical to the baseline apart from the appended lines. All checks
pass: 40/40 heads, 40/40 probes, no collisions, baseline-equivalent.

All prior evidence (61 originals, qualified negative/crossing-positive
step-scaled controls, qualified 54-unknown source profile) is unchanged; no
production pin/app/engine/manuscript change; no native run, no push.

Next: predeclare and run the actual native static/Full-Jacobian sub-gate —
assemble the 94x94 Full matrix at this declared state, verify native sample
equivalence (the new mixed path's forward water/Se/K reproduces the
unextended profile's values at the identical discrete state) and exact
physical-inventory selection (40 conserved soil waters only, excluding the
40 head and 12 reaction coordinates). Only after that passes does gate 3
(full94 static critical-state control) qualify. Source-initial/full-duration/
spatial/N2d/second-fit/observations/mechanics/FS gates remain open;
supervisor active.

Software: `hydrology/a1_mixed_full94.py`, `scripts/a1_mixed_full94_render.py`.
Evidence: Dropbox `Progress/68_A1_Mixed_Full94_Renderer_2026-12-24/offline/{summary.json,extended/}`.

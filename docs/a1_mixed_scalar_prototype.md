# Mixed JSON scalar prototype status

Current status: the head-local refactor passes scalar static controls; see [verified prototype](a1_head_local_retention.md). The initial timeout below remains preserved. Coupled/transient/application qualification remains open.

### N3g11j mixed JSON prototype — first probe timed out, 21 December 2026

Implemented the isolated mixed-water/head JSON profile and six-unknown scalar
harness, preserving original templates and engine source. The single predeclared
static probe reached its125-second timeout before writing state/material/matrix
samples. No material, residual, matrix, restoration or transient qualification is
claimed. Build logs, binary, exact model, template, declarations and timeout are
preserved; no missing output was manufactured. No reference/history solve ran.

Source inspection identifies a nested-probe lock path: the rigid head inflow
reads aux_water.v, whose soil constitutive water reads aux_head.v. Both calls
enter Block::GetAvgOverLinks, which holds the same unnamed OpenMP critical region
while evaluating link quantities. The build uses OpenMP. This is consistent with
a non-reentrant nested lock; no runtime stack was captured, so the exact hang
location is not claimed proven. Phase61's design review missed this locking
restriction even though the expression dependencies are algebraically acyclic.

All61 originals, engine/source/object/binary/profile/cache/pin checks pass. No
engine, equation, tolerance, production pin or manuscript change occurred.

Next: save one bounded refactor/control. Evaluate the rigid retention water
locally in the head block using the identical forward law/material/volume,
so its only remote probe reads the soil's plain conserved coordinate. Keep the
soil head probe direct to the auxiliary stored head; prevent nested averages.
Archive exact executed62 source before changing its two prototype files, prove
matching material/volume/law copies, then run exactly one six-state static probe
with the same original gates. No coupled/full94/history/FD-sweep work until it
passes. Other hydrology/observations/mechanics/FS gates remain open; no push or
messages; supervisor active.

Evidence: Dropbox Progress/62_A1_Mixed_JSON_Scalar_Prototype_2026-12-21/{Plan.json,native/provenance.json,native/failure.json,native/build.log,native/scalar/}. This experimental profile is not used by the app or production engine.

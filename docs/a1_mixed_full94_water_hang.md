# Full94 native run with the corrected A1 Mixed Water node type: hangs, unresolved

### N3g12d full94 A1-Mixed-Water native attempt — blocked (hang), not a numeric failure, 24 December 2026

**Fourth sub-step of gate 3**, following phase70's diagnosed failure (wrong
soil node type). `hydrology/a1_mixed_full94_water.py` rewrote the node
layer to use the real `A1 Mixed Water` block type, merging in the per-node
`tri_mean_*` hooks from `hydrology.a1_element_native.components(geometry)`
exactly as `hydrology.a1_scaled_element.render` already does for `A1 Scaled
Reference Soil`, reusing the existing per-edge `A1 Element Edge {e}` link
templates and the rain/cap/ledger wiring (both confirmed generic over block
*name*, reading `Storage`/`physical_water`/`conductivity_y` by field name,
not block *type*). Declaration order keeps the old 54 indices first and
appends the 40 head coordinates, per the design doc's explicit requirement.

**This is a genuine blocker, not a failed numeric comparison.** The freshly
compiled native probe binary -- the *same* binary that, minutes earlier,
ran phase70's wrong-node-type 94-unknown model to completion -- hangs
indefinitely on this model. Evidence gathered before stopping:

1. Reproduces across 4 independent runs with different output paths.
2. `ps` consistently shows 0% CPU and kernel state `S` (sleeping), never
   `R` (running) -- a genuine wait, not a compute-bound spin loop.
3. `/proc/<pid>/wchan` reports `do_wait` (waiting on a child), with one
   open socket fd -- inconclusive on its own, but rules out a simple
   CPU-bound Newton/FD loop.
4. Not a Qt/D-Bus/X11 session issue: rerunning with a fully sanitized
   minimal environment (`env -i`, no `DISPLAY`/`DBUS_SESSION_BUS_ADDRESS`/
   `XDG_*`) reproduced the identical hang.
5. Not sheer problem size: the same binary, same 94-unknown count, same
   build, ran phase70's model (also 94 unknowns, also 40 per-node merged-
   template types) to completion fast, moments earlier. 94 unknowns and
   40 distinct per-node types are not inherently slow for this engine.

The one structural difference from the working phase70 model is the soil
node type itself: `A1 Mixed Water {i}` (merged with `tri_mean_*`) instead
of `A1 Scaled Reference Soil` (also merged with `tri_mean_*`, in the
working model). The most likely candidate is `A1 Mixed Water`'s own
`pressure_head = aux_head.v` field -- an across-link probe read that every
downstream constitutive field (`Se`, `theta`, `K_sat`-derived conductivity)
transitively depends on -- now combined with 40 nodes' worth of per-
triangle mean-conductivity cross references. This exact field pattern
works fine at the already-qualified 2-node pair scale (phases 61-67,
`hydrology/a1_mixed_pair.render`); whether it is the field itself or an
interaction that only appears at this node count/mesh density is not yet
established.

No `gdb` backtrace could be taken: `ptrace_scope` denies attach for a non-
root user, and per the standing instruction to never weaken a security
control, that restriction was left as-is rather than relaxed to debug
further.

Preserved (no further run attempted): hung model inputs
(`full94_water.ohq`, `full94_water_components.json`, `expected.txt`,
`build.log`, `full94_water_scope.json`) under Dropbox
`Progress/71_A1_Mixed_Full94_Water_Hang_2026-12-24/hung/`. No `matrix.txt`/
`native.log` exists since the probe never completed or printed anything.

Next: before any further full-scale attempt, build a minimal (2-4 node,
1-2 triangle) `A1 Mixed Water`-based FEM mesh test -- a tiny synthetic
geometry, not the real 40-node case -- to isolate whether the hang is
inherent to `A1 Mixed Water`'s own field definitions (reproduces even
tiny) or an interaction that only appears at this node count/mesh density
(does not reproduce tiny). Do not retry the full 94-unknown native run
blind until that smaller test either reproduces the hang (pointing at a
specific field) or passes (pointing at a scale-dependent cause requiring a
different fix, e.g. a reduced/partitioned probe scheme). Source-initial/
full-duration/spatial/N2d/second-fit/observations/mechanics/FS gates
remain open; supervisor active. No push, no manuscript/production-pin
change; this blocker does not touch the production engine pin or any
prior qualified evidence.

Software (preserved, not yet passing): `hydrology/a1_mixed_full94_water.py`,
`scripts/a1_mixed_full94_native_jacobian.py` (updated to call it).

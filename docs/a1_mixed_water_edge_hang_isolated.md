# Full94 native hang isolated: a two-hop connector-probe pattern, not scale

### N3g12e full94 A1-Mixed-Water/Edge hang isolation — root pattern found, design-level question raised, 24 December 2026

**Follow-up to phase71's unresolved hang.** Built progressively smaller models
on the same minimal 3-node, 1-triangle synthetic geometry (not the real
40-node mesh), each run bounded by a 60-second timeout, to isolate the exact
cause rather than guessing:

1. Full `A1 Mixed Water` + `Head` + `Probe` + `Edge` (`flow=algebraic_flux`,
   matching the repo renderer exactly) -- **hangs** (60s timeout), reproducing
   phase71's finding at 3 nodes instead of 40. This alone already rules out
   scale as the cause.
2. Same, but with the `Edge` link removed entirely -- **fast**, fails on an
   ordinary (and expected, since this throwaway script's reference values
   were not tuned for a real pass) `initial storage mismatch`, not a hang.
3. Same as (1), but `Edge.flow` left at its inert seed default (`0`,
   *not* overridden to `algebraic_flux`) -- **still hangs**. So it is not the
   active physical-flow computation during a Newton/residual solve that
   triggers it.
4. Same as (3), but `A1 Mixed Water`'s `conductivity_y` field overridden to
   a plain constant value, bypassing its `Se`/`K`/`pressure_head`/probe
   expression chain entirely -- **fast**, same ordinary `initial storage
   mismatch`, not a hang.

**Root pattern isolated:** the native engine hangs specifically when an
`A1 Element Edge` link's `tri_probe_e`/`element_conductivity` fields read a
node's `conductivity_y` across the edge (`.s`/`.e`), **and** that
`conductivity_y` is itself an expression that transitively depends on a
cross-block probe average (`aux_head.v`, itself reading `Head{i}`'s
`pressure_head` through the `A1 Mixed Probe` link). It reproduces
identically at 3 nodes and (per phase71) at 40, and regardless of whether
the edge's flow is physically active. This points to expression-graph
construction or eager (`includeinoutput`) evaluation, not an active solve
loop, as where the hang originates -- consistent with the observed `S`
(sleeping) process state and absence of CPU usage from phase71.

**This nested two-hop connector-probe pattern does not occur anywhere in
the currently-qualified codebase.** The pair model's `Water`-`Head`
coupling (phases 61-67) has no `Edge`; the ordinary FEM mesh's `Edge`-`Node`
coupling (`a1_scaled_element`, N3g11b/c) has no probe indirection on
`conductivity_y`. As literally specified in
`docs/design/mixed_pressure_water.md`, extending the mixed formulation to
the real irregular 40-node mesh via `A1 Element Edge` appears to hit a
genuine engine-level limitation in this specific pattern -- a design-level
finding, not a bug in this renderer's own bookkeeping, and not something
to silently work around (per the standing instruction never to silently
change equations or representations without review).

No change was made to the design doc, the engine source, or any equation.
The four throwaway reproduction scripts are preserved as research evidence
under Dropbox `Progress/72_A1_Mixed_Water_Edge_Hang_Isolated_2026-12-24/diagnostic_scripts/`
(not committed to the repo: they are diagnostic-only, hardcoded-geometry
probes, not reusable pipeline software).

Next: before any further native work on the full94 FEM-mesh gate-3
control, this needs either (a) a different edge-conductivity mechanism
that avoids a live two-hop probe chain, or (b) explicit review/
authorization, since it may require a genuinely different native
representation than the design doc currently specifies. This specific
sub-task is paused pending that; other open tasks (source-initial/full-
duration/spatial/N2d/second-fit/observations/mechanics/FS, and the
independently-available fine-mesh hydrologic accuracy task in
Project/Remaining_work.md) remain unblocked by this finding and available
for the next tick.

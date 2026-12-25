# Full94 mixed analytic block-Jacobian identity: offline check only

### N3g12b full94 analytic block-Jacobian — passed, 24 December 2026

**Second sub-step of gate 3**, still entirely offline — no native binary ran.
It builds the 94x94 analytic Newton-Jacobian block structure implied by the
mixed formulation's "Mathematical checks required" section and verifies two
claims from that design doc as pure linear algebra, independent of any
native solve.

At a uniform strictly-unsaturated reference pressure (-0.1 m, the same
state already qualified for the 54-unknown profile in N3g11b), using
`hydrology.a1_precise_cap_reference.PreciseLaw.pressure_jacobian` (already-
qualified machinery, unchanged) for `J_h = dF/dpressure_head` and capacity
`C`:

- The retention row `G_i = [W_i(h_i)/mu - eta_i]/tau_h` is exactly zero
  (`0.0` to the last bit) at the reference state the heads/storages were
  built from, since that state is self-consistent by construction.
- Eliminating the 40 soil-eta unknowns using the 40 head/constraint rows
  reduces the 80x80 soil+head block to the design doc's claimed pressure-
  primary backward-Euler Jacobian `(ell/mu)[C/dt + J_h]`, to relative error
  `9.03e-17` (machine precision) -- confirming the doc's algebraic claim is
  correct, not merely plausible.

The soil-eta row has **no** spatial term against other eta columns in the
mixed formulation (all spatial coupling moves to the eta-row/head-column
block), unlike the existing non-mixed 54-unknown system's eta-Jacobian
(which embeds the spatial term via the old eta->head chain rule) -- this is
a structural difference worth recording explicitly, since reusing the old
eta-eta spatial block here would have been wrong.

The 12 reaction/2 ledger rows are unaffected (zero coupling to the new head
coordinates), carried over unchanged from the qualified 54-unknown profile.

This is a mathematical-structure check only: no native execution, no
Full-Jacobian dump, no native-sample-equivalence, no physical-inventory-
selection claim.

Next: predeclare and run the native generic Full-Jacobian probe
(`scripts/native/a1_water_jacobian.cpp`, already compiled/used for the
ordinary and generic-scaled 54-unknown profiles, dimension-generic) against
the full94 renderer's model from phase68, using this 94x94 analytic matrix
(extended with the unchanged cap/ledger rows) as its `expected.txt`
reference. Only after that native comparison passes does gate 3 (full94
static critical-state control) qualify. Source-initial/full-duration/
spatial/N2d/second-fit/observations/mechanics/FS gates remain open;
supervisor active.

Software: `scripts/a1_mixed_full94_jacobian.py`.
Evidence: Dropbox `Progress/69_A1_Mixed_Full94_Analytic_Jacobian_2026-12-24/offline/{summary.json,full_soil_head_block.txt}`.

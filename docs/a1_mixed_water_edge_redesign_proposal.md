# Candidate redesign to avoid the two-hop edge-conductivity probe chain

**Status: proposal only. Not implemented. Not authorized. No change made to
`docs/design/mixed_pressure_water.md`, the engine, or any equation.** Written
in response to N3g12e's finding
([hang isolation](a1_mixed_water_edge_hang_isolated.md)) at the request of a
question raised outside this tracking system; recorded here so the next
native-math tick (or a human reviewer) has a concrete option to accept,
reject or refine rather than re-deriving it from scratch.

## The problem, restated precisely

In the mixed pressure-water design, each soil node's hydraulic constitutive
fields (`pressure_head`, `Se`, `theta`, `conductivity_x/y`) are evaluated from
`aux_head.v`, a probe average that reads the paired **auxiliary rigid-head
node's** `pressure_head.e` across a zero-flow connector (see
`docs/design/mixed_pressure_water.md`'s proposed connector). That is already
one hop (soil's own conductivity depends on a value read from another block)
and is already qualified for the pair model (phases 61-67), which has no
`A1 Element Edge`.

Extending this to the real 40-node mesh requires an `A1 Element Edge` between
adjacent soil elements, whose `tri_probe_e`/`element_conductivity` fields read
each endpoint soil node's `conductivity_y`. Because that `conductivity_y` is
itself the one-hop probe-derived expression above, the Edge's read becomes a
**second** hop: Edge -> Soil.conductivity_y -> probe -> Auxiliary.pressure_head.
N3g12e isolated this exact nested pattern (Edge cross-reading a Node field
that is itself a cross-block Probe average) as the reproducible hang trigger,
independent of scale and of whether the edge's flow is physically active --
consistent with the hang originating in expression-graph construction or
eager (`includeinoutput`) evaluation, not an active solve loop.

## Candidate fix: move conductivity onto the auxiliary node; have Edge read it directly

Instead of the **soil** node evaluating `conductivity_x/y` from its probed
head and the Edge reading it from there, have the **auxiliary rigid-head
node** evaluate `conductivity_x/y` directly from its own locally-held `u_i`
(`h_i = ell*(u_i - 10)` is already a plain local expression of the
auxiliary's own state -- no probe needed to get it). Then attach `A1 Element
Edge`'s two endpoints to the pair of **auxiliary** nodes for the two adjacent
elements, not to the soil nodes.

From the Edge's perspective this is now a **single** hop: Edge ->
Auxiliary.conductivity_y, where `conductivity_y` is a direct, local
expression of that same block's own state. No probe average sits between the
Edge's read and the value it ultimately depends on. The soil-node <-> 
auxiliary-node probe pairing used for the water balance (phases 61-67's
`aux_head`/`aux_coordinate`/`aux_water` probes) is unaffected; this only
changes which block the Edge attaches to and which block owns the
constitutive-conductivity expression.

This is consistent with standard practice in the Richards-equation
mixed/dual-variable literature for avoiding exactly this kind of nonlinear
circularity: face/edge transmissibility is normally computed from
**local, directly-held** nodal or cell values (via arithmetic, geometric or
harmonic averaging of each side's own conductivity), not through an indirect
chain -- see e.g. the equivalent-conductivity comparison in Belfort &
Lehmann (2005, *Vadose Zone Journal*) and the general mixed-hybrid-FE
treatment in Schneid, Knabner & Radu (2004, *Numerische Mathematik*).

## Alternatives considered

| Option | Assessment |
|---|---|
| Lag conductivity via a past-value getter (read last iterate's head, a plain number, breaking the live expression link) | **Not available**: the design doc's own Source/API findings table already checked the expression grammar and found only `.s`/`.e`/`.v` suffixes exist; "a proposed `.p` getter for past head/water is not available in this grammar." Would require an engine change, which the design doc explicitly deferred ("new generic nonlinear-storage engine mapping... not needed for the first prototype"). |
| Kirchhoff transform (standard technique in the Richards-equation literature for removing nonlinear-conductivity circularity by changing the state variable) | Textbook-standard (Berninger, Kornhuber & Sander and follow-ups), but a heavier, global reformulation of the state variable across the whole mixed scheme -- likely disproportionate to "a bounded prototype" as the design doc frames it. Recorded as a fallback if the auxiliary-node fix below does not work. |
| Move conductivity to the auxiliary node; Edge reads auxiliary directly (this proposal) | Minimal, uses only the already-qualified `.s`/`.e`/`.v` grammar and the already-qualified probe mechanism, just reattaches which block owns one field and which block the Edge's endpoints are. No new engine feature. |

## What this does *not* resolve, and what still needs checking before any attempt

- Whether `A1 Element Edge` needs anything else from the **soil** node besides
  conductivity for its flow computation (e.g. storage, water, or other fields
  used in `tri_probe_e`/`element_conductivity` beyond `conductivity_y`) has
  not been re-audited here. If it does, those reads would need the same
  treatment or a separate justification for why they don't recreate the
  two-hop pattern.
- Whether reattaching the Edge's endpoints to auxiliary nodes changes any
  other existing Edge bookkeeping (indices, naming, the renderer's own
  94-coordinate decoder) is unverified.
- This is a **design proposal**, not a tested mechanism. If authorized, it
  should go through the design doc's own staged-gate discipline from the
  top: a new, small, bounded gate-1 static multi-probe control first (mirroring
  gate 1's existing six-unknown probe pattern), not a direct retry of the
  phase71/72 transient attempt.

## Recommendation

This needs explicit review and authorization before any implementation
attempt -- it would change which block owns a constitutive field and which
nodes an Edge link attaches to, which is a real change to the design doc's
specified mechanism, not a renderer bug fix. If accepted, treat it as a new
bounded gate-1 task with its own predeclared acceptance criteria, not a
resumption of the paused phase71/72 attempt.

## Sources consulted

- [Belfort, B. & Lehmann, F. (2005). Comparison of Equivalent Conductivities
  for Numerical Simulation of One-Dimensional Unsaturated Flow. *Vadose Zone
  Journal*.](https://acsess.onlinelibrary.wiley.com/doi/10.2136/vzj2005.0007)
- [Schneid, E., Knabner, P. & Radu, F. (2004). A priori error estimates for a
  mixed finite element discretization of the Richards'
  equation.](https://www1.am.uni-erlangen.de/research/publications/Jahr_2004/2004_SchneidKnRadu_APrioriErrorEstimatesForAMixedRichardsEquation)
- [Berninger, H., Kornhuber, R. & Sander, O. Fast and robust numerical
  solution of the Richards equation in homogeneous
  soil.](https://fis.tu-dresden.de/portal/en/publications/fast-and-robust-numerical-solution-of-the-richards-equation-in-homogeneous-soil(c6dda3a3-d0d5-44f5-b68a-be7e1b194a61).html)
- [Computation of variably saturated subsurface flow by adaptive mixed hybrid
  finite element
  methods.](https://www.sciencedirect.com/science/article/abs/pii/S0309170804000600)

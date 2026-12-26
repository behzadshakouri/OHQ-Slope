# Candidate redesign to avoid the two-hop edge-conductivity probe chain

**Status: the core mechanism below (reattach `A1 Element Edge` to the
auxiliary node) is withdrawn -- found, on closer code-level research, to
break physical mass conservation. See "Correction" below, which is the
current state of this proposal. Nothing in this document has been
implemented, authorized, or made into a change to
`docs/design/mixed_pressure_water.md`, the engine, or any equation; it
remains a record of what was considered.** Written in response to
N3g12e's finding ([hang isolation](a1_mixed_water_edge_hang_isolated.md))
at the request of a question raised outside this tracking system;
recorded here so the next native-math tick (or a human reviewer) has a
concrete option to accept, reject or refine rather than re-deriving it
from scratch. The original proposal (unchanged below, for the record) is
followed by a correction found by reading the actual component
definitions more closely.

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
| Move conductivity to the auxiliary node; Edge reads auxiliary directly (this proposal) | **Withdrawn, 25 December 2026** -- reattaching the Edge there redirects real mass flow onto the auxiliary node's rigid, inventory-excluded storage. See "Correction" below. |
| Keep Edge attached to the soil node; give the soil node decoupled single-hop probed fields for both `head` and `conductivity_y` (sourced locally from the auxiliary node) | **Tested and failed, 25 December 2026.** Preserves the correct mass-flow target, but still hangs at minimal scale. See "Second correction" below. |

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

## Correction, 25 December 2026: the core mechanism is withdrawn

Read the actual component definitions this proposal was reasoning about
in the abstract (`components/a1_mixed_pressure_water.json`,
`components/a1_element_probe.json`, and the full94 renderer,
`hydrology/a1_mixed_full94_water.py`) rather than continuing from the
design doc's prose alone. Three concrete findings, in order:

1. **The Edge needs more than `conductivity_y` from its endpoints.**
   `A1 Element Edge`'s own `algebraic_flux = transmissibility*(head.s -
   head.e)` reads `head` from both endpoints too (this is the "what else
   does Edge need" question the original proposal above left explicitly
   unchecked). On `A1 Mixed Water`, `head = centroid_elevation +
   pressure_head`, and `pressure_head` is itself `aux_head.v` -- so
   `head.s`/`head.e` goes through **the same probe** as `conductivity_y`
   does. Moving only `conductivity_y` to the auxiliary node, as proposed
   above, would leave `head` still routed through the probe -- an
   incomplete fix on its own.
2. **The Edge's `flow` field moves real mass between exactly the two
   blocks it reads `.s`/`.e` from -- there is no separate "read" vs
   "flow-target" endpoint pair anywhere in this component system.** The
   full94 water renderer sets `edge['flow'] = algebraic_flux` (the base
   `A1 Element Probe Edge` template defaults `flow` to `0`, i.e.
   diagnostic-only, as used by the already-qualified frozen/native
   calibration controls). Both `A1 Mixed Water.Storage` and `A1 Mixed
   Head.Storage` are `massbalance=true` balance fields driven by `flow`
   -- standard semantics in every link definition checked in this repo's
   `components/*.json` is that `flow` debits/credits exactly the link's
   own `from`/`to` blocks. No mechanism was found for a link to read one
   pair of blocks' fields while crediting a different pair's balance.
3. **Therefore, reattaching the Edge's endpoints to the auxiliary
   (`A1 Mixed Head`) nodes, as proposed above, would redirect real
   lateral mass flow onto `A1 Mixed Head.Storage` -- which is marked
   `rigid=true` and documented in its own component definition as
   "excluded from physical inventory."** That is almost certainly wrong
   for representing real inter-column Darcy flow: the water would move
   into a bookkeeping coordinate, not the real soil-moisture store. This
   also contradicts an earlier, already-settled finding: N3g12c
   (`a1_mixed_full94_native_attempt.md`) explicitly fixed the full94
   node-type mismatch by keeping "the existing per-edge `A1 Element Edge
   {e}` link templates... unchanged" -- i.e. attached to the soil nodes
   -- and changing only the node *type*, not the Edge's attachment. This
   proposal's core mechanism re-opened a question N3g12c had already
   closed, without cross-checking that finding first.

**What remains viable, and what is still genuinely open.** The
underlying instinct -- compute a constitutive field locally on whichever
block owns it, not through a chain that reads another block's probe --
may still be salvageable, but only in a form that leaves the Edge
attached to the soil (`A1 Mixed Water`) nodes, so real mass keeps
flowing to the real storage. Since *both* `head` and `conductivity_y` on
the soil node currently derive from the same `aux_head.v` probe (finding
1 above), such a fix would need to give the soil node a decoupled,
single-hop path for both fields, not just one -- e.g. exposing
additional probed fields on the existing `A1 Mixed Probe` link so each
resolves in one hop to a purely local auxiliary-node expression, instead
of threading through `pressure_head`. **Whether that actually avoids the
hang is unverified and not derivable from the component definitions
alone** -- the hang's precise trigger was only ever characterized
empirically (N3g12e's isolation experiments), not derived from a known
mechanism, and the already-working frozen/native case shows that an
Edge<->Node bidirectional probe pair (`tri_probe`/`tri_mean`) is *not*
by itself the problem -- only its combination with the additional
cross-block `aux_head` probe is implicated, and no replacement structure
has been tested. Any further progress needs a new isolated gate-1 static
experiment, exactly as this document's original Recommendation already
said -- that recommendation stands, with the specific mechanism it
pointed to now known not to be the right one to test.

No code, design doc, or equation was changed to produce this correction;
it is a research finding about this proposal document, not an
implementation.

## Second correction, 25 December 2026: the decoupled-probe variant was tested and also fails

The "what remains viable" paragraph above proposed exposing additional
probed fields on `A1 Mixed Probe` so `conductivity_y` resolves in one hop
to a purely local auxiliary-node expression, and flagged this as
unverified. It has now been tested directly (N3g12i, bounded minimal
native control, same 3-node/1-triangle scale and 45s timeout N3g12e
used): `conductivity_y` was given its own self-contained probe field
(`.s`/`.e` only, no routing through `pressure_head`), and the native
probe **still hangs**. Full writeup: `Progress/
73_A1_Decoupled_Probe_Gate1_Test_2026-12-25/README.md` in the research
Dropbox.

The reason, traced through the actual dependency graph: `Edge`'s
`tri_mean_e.s` read needs `tri_probe_e.v` (one `.v`, held while
resolving), and `tri_probe_e`'s own formula reads `conductivity_y.s/.e`,
which in this test needed a *second*, nested `.v` -- just to a
differently-named, self-contained field instead of `aux_head`. Relocating
*which* field carries the auxiliary dependency does not reduce how many
`.v`-type link reads must resolve while another is still in progress.
The whole "new probed fields on the existing Probe link" family is now a
tested, failed candidate, not an open option -- renaming fields again
without changing that nesting structure would not be expected to behave
differently, though this was not exhaustively tried for every possible
field layout. The Kirchhoff-transform fallback (heavier, full
state-variable reformulation) is the only remaining untested direction,
or full94's native FEM-mesh extension can be paused for this paper. No
code, design doc, equation or engine source was changed; the test script
is preserved as research evidence only, not committed to the repo.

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

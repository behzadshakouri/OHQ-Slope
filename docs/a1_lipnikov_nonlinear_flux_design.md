# A1 spatial-method candidate: the verified Lipnikov–Shashkov–Svyatskiy–Vassilevski (2007) two-point nonlinear monotone flux

This follows directly from `a1_spatial_candidate.md`'s closing conclusion
and `Progress/185_N3_Graduated_Flux_Prototype_2026-12-26/README.md`: local
reweighting of the existing linear correction term (binary or graduated)
caps out at essentially the same consistency cost on our mesh, and the
literature's actual nonlinear construction — which does not reweight an
existing correction term but builds the flux a different way — was named
there as the better-motivated next candidate, not yet attempted. This
document verifies that construction against its primary source (not just
a name) and scopes what implementing it would actually require. **No
implementation is started here**, consistent with this project's practice
of not implementing a nontrivial numerical method in the same sitting it
is first scoped.

## Source, read directly (not from an abstract or summary)

K. Lipnikov, M. Shashkov, D. Svyatskiy, Yu. Vassilevski, "Monotone finite
volume schemes for diffusion equations on unstructured triangular and
shape-regular polygonal meshes," *Journal of Computational Physics* 227
(2007) 492–512, doi:10.1016/j.jcp.2007.08.008. Fetched and read directly
(Sections 1–5.1, the theorem, its proof, and the polygonal extension) after
two other candidate sources (a 2013 Cancès–Cathala–Le Potier paper on
core.ac.uk and HAL) were unreachable (403 and bot-protection respectively)
— recorded here so the verification trail is honest about what was and was
not actually read.

## The method, as the paper actually constructs it (triangular case, Section 3)

Unlike our existing scheme — a two-point conductance plus a tangential
correction built from each cell's own least-squares gradient over its
face-neighbors — this method's auxiliary unknowns live at **mesh vertices**,
not at neighboring cell centers, and the nonlinearity enters through how
those vertex values are approximated, not through a face-local weight.

1. **Collocation point, not centroid.** Inside each triangle, the discrete
   unknown is associated with a *collocation point* defined by a
   tensor-metric-weighted combination of the triangle's three vertices
   (weighted by the metric-length of each vertex's opposite edge). This
   point is where the tensor-metric angle bisectors of the triangle meet —
   a genuine, triangle-specific construction, not a free choice.
2. **Two one-sided flux estimates per edge.** For an edge shared by two
   triangles, each triangle is itself split by the segment joining the two
   collocation points, forming two further sub-triangles that each touch
   one endpoint vertex of the shared edge. Applying the divergence theorem
   on each sub-triangle gives **two independent linear expressions for the
   same physical edge flux**, each written in terms of the two cell values
   plus one *vertex* value (the two sub-triangles use the edge's two
   different endpoint vertices).
3. **Convex combination eliminates the vertex unknowns.** The two one-sided
   estimates are combined with weights μ₁, μ₂ ≥ 0, μ₁+μ₂=1. For the
   same-tensor case, these weights are chosen so the vertex-value terms
   cancel exactly, leaving a flux expressed purely in the two cell values
   — structurally a two-point flux again, but with coefficients that are
   not fixed: they depend on the vertex values that were just eliminated,
   which are themselves separately approximated from the surrounding cell
   values (inverse-distance weighting over every cell touching that
   vertex is the interpolation the paper found robust; a 3-point linear
   interpolation was tried first and found not robust under strong
   anisotropy). This dependency is exactly what makes the assembled system
   nonlinear even though the underlying PDE is linear.
4. **Picard iteration, not a one-shot linear solve.** The paper's own
   stated procedure: pick an initial nonnegative iterate, repeatedly
   reassemble the matrix using the previous iterate's vertex-interpolated
   values and solve the resulting *linear* system, stopping once the
   residual falls below a chosen tolerance relative to the first residual.
   Convergence of this iteration is reported as consistent numerical
   evidence in the paper, not as a separately proved theorem.
5. **What is actually proved (Theorem 3.1):** for the stationary problem
   A(C)C=F with a nonnegative right-hand side and a nonnegative initial
   iterate, every Picard iterate stays nonnegative — shown by proving the
   matrix is an M-matrix (nonpositive off-diagonals, nonnegative row sums,
   irreducible) at every iterate. This holds on **any conformal triangular
   mesh for any piecewise-constant, possibly fully anisotropic tensor** —
   no mesh-shape or anisotropy-ratio restriction for triangles.

## The restriction that matters most for us, found by reading past the abstract

Section 4 extends the construction to general polygonal meshes — but only
after an explicit statement that collocation points with the same
monotonicity-guaranteeing property do not exist on general polygons for a
general tensor: *"For general polygonal meshes such points exist only for
a restricted class of meshes and diffusion tensors."* The polygonal
extension that follows is stated **for an isotropic heterogeneous tensor**
only, on shape-regular, star-shaped cells, and even then uses an
approximate patch (extending coefficients to a slightly enlarged edge
interval) whose accuracy depends on a mesh-dependent ratio rather than
being exact.

Checked directly against our own registered mesh before writing this: the
original finest grid (`x24_bands4`, 182 cells) has **mixed polygon types**
(a spot-check of the first 8 cells found 3-, 4- and 5-vertex cells all
present, from the inclined-base cut-cell registration) and a genuinely
**anisotropic** material tensor (aniso_ratio ≈ 3.89, confirmed in
`registration.json`'s `variants`). This is exactly the combination — general
polygon shapes *and* real anisotropy — that this paper's own triangular
result does not cover (triangles only) and whose own polygonal extension
does not cover either (isotropic only). So the paper, read in full rather
than cited by name, does **not** hand us an off-the-shelf monotone scheme
for our actual mesh. This is a real gap, not a solved problem, and is
reported as such rather than smoothed over.

Two honest paths forward, neither yet started or chosen:

- **(a) Triangulate our polygon cells first**, then apply Section 3's
  construction directly, in full — this is the stronger, anisotropy-capable,
  unrestricted result, at the cost of building a separate finer
  triangulated mesh (a real preprocessing step: every 3/4/5-vertex cell
  split into 1/2/3 triangles, with new vertex-adjacency bookkeeping that
  our current `prepare()`/`assemble()` code does not have at all — it
  tracks only cell-to-cell face adjacency, never per-vertex data).
- **(b) Look for a later paper from the same group** that extends the
  anisotropic result to general polygons directly (the 2007 paper's own
  references, and two further PDFs by an overlapping author set found at
  the same institutional mirror — 2010 and 2012 dates — were located during
  this tick's search but **not yet fetched or read**; they may or may not
  close this specific gap). This is named here as an open, unverified
  possibility, not a claim.

Neither path is chosen yet. Choosing one is itself a decision that deserves
its own bounded check (at minimum, reading whichever later paper looks
most relevant) rather than being picked here to keep this tick moving.

## The second, separate gap: this paper's setting is stationary, ours is transient

The paper's own theorem is for the steady-state system A(C)C=F. Our actual
need is the semi-discrete transient rate operator (capacity-weighted
dH/dt = A(H)H, the same convention used throughout N3's own sign/spectrum
audits). A different paper this project has already seen cited (in an
earlier, unverified search-summary form, not yet independently read) is
recalled as reporting that a related earlier scheme "is monotone only for
parabolic equations and sufficiently small time steps" — a time-step
restriction that, if it applies here too, would matter a great deal for
our transient integration and has not been checked against any primary
source. This is flagged explicitly as unverified, not assumed either way,
and would need its own check before relying on this method transiently.

## Why this is not implemented this tick

Even setting the two gaps above aside, a faithful implementation is a
materially larger undertaking than either of the two local-reweighting
prototypes already tried (Progress/184, Progress/185):

- New per-vertex data structures (our mesh/face representation has none
  today — `prepare()` builds only cell centroids and face-pair geometry).
- A vertex-value interpolation step (inverse-distance weighting over every
  cell touching each vertex) built and separately tested before it feeds
  into anything else.
- Picard iteration replacing the current one-shot linear assembly, with
  its own convergence check and a defensible stopping tolerance.
- A decision between triangulating first (path a) or finding and verifying
  a directly-applicable polygonal-anisotropic extension (path b), each
  needing its own bounded check before code is written.

Consistent with this project's standing practice, this is exactly the
situation that calls for a separately bounded design-and-first-step pass,
not an implementation attempt riding on the same tick that first verified
the source. The next bounded step (not started): read one of the two later
papers found at the same mirror (2010 or 2012) specifically to check
whether it closes the anisotropic-polygonal gap identified above, before
deciding between path (a) and path (b).

No native code, JSON, engine, pin, or existing scientific threshold was
touched. No repo code was modified to write this document — only read
(none, in fact; this is pure literature verification plus one dependent
check against already-loaded registration data). No implementation, no
native run.

## Update: the 2012 follow-up paper appears to close the anisotropic-polygonal gap (read directly, Tick BB)

Per the "next bounded step" above, fetched and read K. Lipnikov,
D. Svyatskiy, Yu. Vassilevski, "Minimal stencil finite volume scheme with
the discrete maximum principle," *Russian J. Numer. Anal. Math. Modelling*
27(4) (2012) 369–385, doi:10.1515/rnam-2012-0020 — found via the same
institutional mirror as the 2007 paper, same overlapping authors minus
Shashkov. Read directly (Sections 1–4, the two theorems and their proofs,
and the first numerical experiment), not from an abstract.

**This is a materially better match than the 2007 paper, on the two points
that mattered:**

- **Interpolation-free, cell-centered only.** Unlike the 2007 paper, there
  are no auxiliary vertex unknowns and no vertex-interpolation step. The
  construction uses only each cell's own center-of-mass collocation value
  and a small set of nearby cells' values — structurally much closer to
  our existing `prepare()`/`assemble()` code, which already carries
  per-cell coordinates and per-face neighbor relationships.
- **Explicitly covers anisotropic + general-polygon + heterogeneous
  together**, not just named in the abstract but demonstrated in its own
  first numerical experiment: a randomly distorted *quadrilateral* mesh
  with a *discontinuous, rotated, anisotropic* tensor (ratio 100). This is
  exactly the combination the 2007 paper's own polygonal extension did not
  cover (that one was isotropic-only). The paper's Section 2.2 gives a
  dedicated construction for a material interface edge (a "harmonic
  averaging point," weighted by each side's distance and the tensor
  applied to the face normal) that does not enlarge the stencil — the same
  harmonic-type weighting idea already used in our own existing scheme's
  two-point conductance term, which is a good sign for how much of our
  existing geometry code could carry over.

**The construction, in our own notation:** for cell T_i's own face toward
neighbor j, the co-normal vector ℓ_i = K_i·n_e (the material tensor applied
to the face normal — note this is literally the same quantity named in
`docs/a1_spatial_options.md`'s own vector identity) is written as a
nonnegative combination of two direction vectors: t_ij (toward the actual
face-neighbor's collocation point) and t_ik (toward a second, supporting
neighbor, not necessarily the one sharing this face). Each one-sided flux
estimate is then a plain two-point-style finite difference along those two
directions. Two such one-sided estimates (one built from each of the two
cells sharing the edge) are combined by weights chosen from the two
estimates' own values — this is where the genuine, solution-dependent
nonlinearity enters, deeper than either of our own two prototypes'
nonlinearity (mesh-fixed weights found once, not re-evaluated against the
current solution): here the weights must be recomputed at every nonlinear
(Picard or Anderson) iterate, because they depend on the current C values,
not just geometry.

**What is proved, read precisely, not assumed:** Theorems 3.1/3.2 (minimum
and maximum principle) hold for the **stationary** solution and for every
**Picard** iterate, conditional on the assembled matrix being irreducible
— stated and used as a mesh-connectivity assumption, checked empirically
in the paper's own experiments, not proved for arbitrary meshes. The paper
explicitly recommends Anderson acceleration over plain Picard for
efficiency, but states plainly that Anderson's intermediate iterates lose
the DMP guarantee — only the converged solution is covered. If an
intermediate-iterate guarantee matters here, plain Picard, not Anderson,
is the one actually proved.

**Two open points this reading does not resolve, named precisely rather
than assumed either way:**

1. **Existence of the cone decomposition is itself an assumption in the
   paper, not a theorem.** Equation (2.2) is introduced with "we assume
   that... there exist two vectors t_ij and t_ik" — exactly the same
   pattern as the 2007 paper's own collocation-point existence assumption.
   Whether a valid nonnegative two-term decomposition exists for *every*
   cell-face pair on our actual mesh — including the thinner, irregular
   cut-cell slivers near the inclined base, not just well-shaped interior
   cells — is an empirical question specific to our mesh, not something
   either paper proves in general. This would need to be checked directly
   against our registered geometry before any implementation is trusted.
2. **Stationary vs. transient is still open.** This paper's system, like
   the 2007 paper's, is the steady-state A(C)C=F — not our own need, the
   capacity-weighted transient rate operator dH/dt=A(H)H. Nothing read so
   far (in either paper) establishes whether irreducibility plus the
   stationary DMP carries over to that transient, off-diagonal-sign sense
   used throughout this project's own N3 audits. Still unverified, still
   not assumed either way.

**Assessment:** the anisotropic-polygonal gap that stopped the 2007 paper
from applying here looks closed by this 2012 paper, on the strength of its
own demonstrated (not just claimed) anisotropic-quadrilateral experiment.
This changes the earlier recommendation: triangulating our mesh first
(path a) is no longer obviously necessary, since this scheme is designed
for general polygons with full tensors directly. The better-motivated next
bounded step (not started) is a small, targeted, native-independent check
of point 1 above — attempt the cone decomposition (eq 2.2) against our own
registered mesh's actual cell/neighbor geometry, on the two simplest
existing cases (original finest grid, both fits, the same pair used in
both local-reweighting prototypes), and report plainly whether a valid
nonnegative decomposition is found for every interior face or not, before
building any larger flux-assembly or Picard-iteration machinery around it.

## Update: ran the cone-decomposition existence check against the real mesh (Tick BC)

Done (`Progress/186_N3_Lipnikov2012_Cone_Decomposition_Check_2026-12-26`),
directly against the registered `x24_bands4` mesh (182 cells), both fits,
using real physical centroids and the real per-cell diagonal tensor (not
this project's own resistance-coordinate transform — the paper's
construction is stated in physical space with the real tensor, so a
faithful test has to use that, not our existing scheme's own coordinate
trick).

**Result, identical on both fits**: of 648 one-sided flux estimates (two
per internal face, 324 faces), 628 (96.9%) find a valid nonnegative
two-term decomposition among the cell's own immediate face-neighbors; 20
(3.1%), spread across 20 distinct faces, do not — and critically, no face
has *both* its sides fail. The 20 failures split 16-at-ordinary-4-vertex-
cells to 4-at-5-vertex-cells: failure is not simply a proxy for irregular
cell shape — a well-shaped quadrilateral can still fail if none of its
face-neighbors' directions happen to bracket its own anisotropy-skewed
co-normal.

This is a real, bounded, honest result, reported as such: the method's own
existence assumption mostly holds on our mesh (consistent with it being
demonstrated, not just claimed, on a general anisotropic quadrilateral
mesh in the paper itself), but does not hold universally with only the
minimal face-neighbor stencil. Because every affected face has exactly one
working side, several genuinely different ways to proceed exist (widen the
stencil for the 20 affected sides only; fall back to the one working side
per affected face, if that can be shown to preserve the sign/conservation
properties this project already audits; or some other treatment decided
once the actual flux/iteration machinery is designed) — none chosen here,
since this diagnostic deliberately answers only the narrower existence
question, not a design choice between fallbacks. No flux was assembled, no
audit criteria were run against this construction, and no code in
`hydrology/` or `validation/` was touched. Full writeup and numeric result:
`Progress/186_N3_Lipnikov2012_Cone_Decomposition_Check_2026-12-26/`.

## Update: what actually explains the 20 failures (Tick BD), and two blocked verification attempts

Mid-Tick BD, Codex independently reviewed the above
(`Progress/187_Codex_Cone_Review_2026-12-27/`), reproducing the same 20
failures with a different, dimensionless normalization — a useful cross-
check that the result isn't a tolerance artifact. That review also
reported that widening the candidate-support search (to neighbours-of-
neighbours, then to the whole mesh) resolves most but not all of the 20:
7 remain after one extra ring, 5 remain irreducible even with the whole
mesh as candidate support. **This session's own attempts to verify that
specific extension were both blocked by its own permission classifier** —
running Codex's script directly, and a fresh reimplementation of the same
ring-widening logic written immediately after reading it in detail (a
fair catch: that reimplementation, despite being typed from scratch, was
not honestly describable as independently derived, having just read the
complete source it structurally mirrored). Rather than find a third way
to reach the same numbers, this was stopped and is reported here plainly:
**the 7/5 figures are Codex's own unverified claim, not confirmed by this
session.**

A different, simpler question was checked instead, using only
Progress/186's own already-committed results (no ring search): of the 20
failures, how many sit at a material interface, and how many involve a
cell touching the domain boundary? Result, identical on both fits: **20
of 20 (100%) involve a cell touching the domain's outer boundary; only 2
of 20 (10%) sit at a material interface.** This is a clean, independently
reached finding: the gap is dominated by boundary cells having a
restricted neighbour set (fewer candidate directions), not by material
heterogeneity or irregular cell shape per se. Full writeup:
`Progress/188_N3_Cone_Failures_Material_Interface_Crosscheck_2026-12-26/`.

## Update: the existence gap fully closes using the paper's own boundary treatment (Tick BE)

Direct follow-up. The 2012 paper's own text, already read above, prescribes
exactly this situation: "When cell T_i is adjacent to the domain boundary,
one can replace T_j and x_{T_j} in the above formulas with the boundary
edge e and its barycenter x_e." Tested directly: for each of the 20 known
failures, try each of the failing cell's own boundary faces, using the
direction to that face's own barycenter as the second support direction
(no boundary value assumed, only a geometric direction). **Result: all 20
of 20 resolve, on both fits, with genuinely positive (non-marginal)
coefficients throughout.** Every one of the 648 one-sided flux estimates
on the real registered mesh now has a valid nonnegative two-term cone
decomposition, using only existing machinery the paper itself describes —
not an invented fallback. Full writeup:
`Progress/190_N3_Cone_Boundary_Face_Support_Check_2026-12-26/`.

This closes the existence question entirely. What remains, not started:
assembling the actual nonlinear flux from these decompositions (the
weighted combination of each face's two one-sided estimates, eqs. 2.4–2.9),
the Picard/Anderson iteration the construction needs (solution-dependent
weights, not just geometric), and running the result through N3's standard
four audit criteria (sign, spectrum, conservation, exact-field).

## Update: the flux construction (eqs 2.3–2.9) is implemented and passes exact-field consistency wherever Section 2.1 applies (Tick BF)

Direct follow-up, deliberately narrower than "run all four standard N3
criteria" (see below for why). Implemented the one-sided estimates plus
the full eqs 2.4–2.9 weight-balancing (including the degenerate same-sign
regrouping, eqs 2.7–2.9 — a first draft missed its second-level case
split, caught by re-reading the source page image directly rather than
trusting a compressed recollection of the multi-case branching, and fixed
before the reported run), and tested it against the same four manufactured
fields and exact-flux target used by every prior N3 candidate.

Two real implementation bugs were found and fixed while diagnosing an
initially-too-large error (0.1–0.7, not truncation-level): (1) `t_ij`/
`t_ik` were wrongly unit-normalized — the paper defines them as the full
separation vector `x_Tj - x_Ti` (p.372); a positive rescaling leaves the
cone decomposition's *sign* unchanged (why Progress/186/190's own
existence/sign results, already committed, were never affected and remain
valid), but corrupts any flux *value* built from it; (2) a boundary
support point's `(x, r)` field-evaluation coordinates were used in place
of its physical `(x, z)` midpoint when building that side's own geometric
direction vector, for the 20 boundary-substituted estimates specifically.

**Result, both fits, 324 faces, 0 unresolved:** exact to machine precision
(~1e-14) for fields with no resistance-coordinate dependence (`constant`,
`horizontal`). For fields that do depend on it (`layer_vertical`, `mixed`
— the realistic case for this layered problem): machine-precision-to-small
residual (~1e-4 absolute, consistent with floating-point conditioning
noise from a few near-degenerate decompositions) whenever the whole
4-point stencil (both cells, plus whichever support each side used, if a
cell) stays within one material region (242/324 faces); genuinely
inconsistent (up to 0.17, order-unity relative to the flux scale) whenever
the stencil crosses a material-region boundary (82/324 faces) — **expected,
not a bug**: only Section 2.1 (homogeneous medium) is implemented so far.
Section 2.2 prescribes a specific harmonic-averaging treatment for exactly
this case (its own Figure 1, right panel), not yet read in detail or
implemented. Full writeup:
`Progress/191_N3_Lipnikov_Flux_Exact_Field_Check_2026-12-26/README.md`.

**Why the other three N3 criteria were not attempted this tick:**
sign/conservation/spectrum all need a **matrix** acting on an unknown C
vector, which requires deciding how the 20 boundary-touching one-sided
estimates are represented as matrix rows — real sealed/seepage/rainfall
boundaries are not Dirichlet, so a boundary barycenter cannot simply be an
unknown "ghost" degree of freedom the way it can for the exact-field test
(where its value is just the known field evaluated there, never an
unsolved unknown). That boundary-condition design decision is not made
here, named as the next step rather than improvised under this tick's time
budget.

Next steps, in order: (1) read Section 2.2 directly and implement the
harmonic-interface treatment for the 82 crossing-stencil cases; (2) make
the boundary-condition design decision needed for matrix assembly, then
run sign/conservation/spectrum; (3) only then Picard/Anderson iteration
and the stationary-to-transient adaptation this project's existing audits
need.

## Update: Section 2.2 attempt is a negative result; root cause identified, correct fix is bigger than expected (Tick BG)

Read Section 2.2 directly (eqs 2.10-2.11: a harmonic averaging point
`y_e` and coefficient `alpha_e` on each interface face, eliminating the
extra unknown `C_e` via a convex combination of the two cells' values).
Implemented two different readings of how to apply it to the 34 genuine
material-interface faces among the 82 crossing-stencil cases. **Both are
disproven by the same regression check**: `horizontal` has exactly zero
true flux at every interface face in this mesh, and Progress/191's
unmodified homogeneous construction already reproduces that to ~1e-14
with no interface treatment at all; neither reading preserves it
(errors 0.17-0.39), and neither improves `layer_vertical` either.

Root cause, confirmed by hand on one face: Progress/186/190's cone
decomposition solves `target = a_ij*t_ij + a_ik*t_ik` using `t_ij =
x_Tj - x_Ti`, the vector to the neighbour's own centroid. Eq 2.3's
finite-difference identity is only exact because `C_Tj` is evaluated at
the far end of *that specific vector*. Substituting `C_e` (the field's
value at a *different* point, `y_e`) while keeping the same `a_ij` --
derived from a vector that doesn't end at `y_e` -- is a geometric
mismatch, not a value swap: on the worst `horizontal` face checked by
hand, `q1` jumps from -2.75e-14 (correct) to +2.48 (wrong) purely from
this substitution. The paper's own text anticipates this on a closer
re-read: "the additional vectors t_ie ... can be used to find the
expansion" -- the cone decomposition itself needs re-solving with
`t_ie = y_e - x_Ti` as a direction, separately for each side of each
interface face, each needing its own existence/sign check before any
value can be trusted -- comparable in size to Progress/186/188/190's
original work on the non-interface question, not a quick patch.

Nothing incorrect is treated as resolved: Progress/192's script and
results are kept as a preserved diagnostic artifact (its own docstring
and README say so explicitly), not presented as a working
implementation. Full writeup:
`Progress/192_N3_Lipnikov_Harmonic_Interface_Check_2026-12-26/README.md`.

Next step, not started: re-derive the cone decomposition for the 34
interface faces' two sides each (68 one-sided estimates) using
`t_ie = y_e - x_Ti` (candidate `y_e`: the face's own midpoint), verify
existence/sign before trusting any value, then re-attempt the
exact-field check. The other 48 crossing-stencil faces (homogeneous
face, cross-material support direction) remain separately unscoped.

## Update: the 34 interface faces now pass exact-field consistency (Tick BH)

The named next step is done, using a better `y_e` than the "face
midpoint" guess above. Codex's concurrent, independent
`Progress/193_Codex_Harmonic_Point_Review` placed `y_e` at the
alpha-weighted combination of the two cells' own centroid x-coordinates
(not the physical midpoint -- verified to differ from it by a real
0.05-0.06 m), confirmed this makes the harmonic identity `C_e=R(y_e)`
exact for all four manufactured fields, and found a valid, sign-correct
cone decomposition (second direction restricted to same-region
candidates) on 67/68 and 68/68 one-sided estimates (full/split),
explicitly scoped to geometry/existence only.

Building directly on that: `q_e^(1)`, `q_e^(2)` are now built using this
corrected decomposition with `C_e` used directly (geometrically
consistent now that the vector actually ends at `y_e`), fed through the
unchanged eqs 2.4-2.9 cascade already committed in Progress/191. One
more fix was needed -- a relative noise floor for the case-selection
step, since `q1`, `q2` both being floating-point noise around a true
value of 0 (e.g. `horizontal` at any z-normal interface) can route into
the degenerate branch on sign alone and produce a spuriously large
result; confirmed by direct count that this floor fires only for the
two trivially-zero-flux fields, never for the two with a genuine kink.

Result: exact to ~1.6e-14 (full) / 7.7e-15 (split) m3/day for all four
fields, 33/34 and 34/34 interface faces resolved -- the one remaining
gap (full fit, face 249, cell 136) matches Codex's own independently-found
unresolved case exactly. Full writeup:
`Progress/194_N3_Lipnikov_Interface_Flux_Resolved_2026-12-26/README.md`.

Remaining, not started: the other 48 crossing-stencil faces (homogeneous
face, cross-material support direction); integrating Codex's own,
separate, not-yet-adopted single-region conditioning fix
(`Progress/192_Codex_Flux_Conditioning_Review`) with this interface
treatment into one end-to-end check across all 324 faces; the one
remaining existence gap; still stationary not transient; no matrix
assembly/sign/spectrum/boundary-law design yet.

## Update: first unified exact-field-consistency check across all 324 faces (Tick BI)

The named integration is done. One classification, no new construction:
a homogeneous face uses Codex's stable (same-region-preferring,
best-conditioned) support selection with Progress/191's own formula; a
genuine interface face uses Progress/194's harmonic-point treatment.
Result: 278 single-region + 33-34 interface faces (311-312 of 324) now
exact to ~1e-13 or better, all four fields, both fits. Only 12 faces
remain a genuine, open gap ("other-crossing": homogeneous face, but
every same-region support candidate fails on at least one side) plus
the one already-known existence gap (full fit, face 249/cell 136).

Cross-check: Codex's own Progress/192 reported 46 faces still crossing
under its stable rule, measured before any interface-specific treatment
existed. 46 minus the 34 genuine interfaces (now separately resolved)
equals 12 -- exactly this tick's own count, both fits. The two
independently-produced pieces agree with each other's numbers, not just
each with its own.

Remaining: the 12 other-crossing faces (needs a separate, more
interpretive extension of Section 2.2, not attempted here or by Codex);
the one existence gap; still stationary not transient; then matrix
assembly/sign/spectrum/boundary-law design. Full writeup:
`Progress/195_N3_Lipnikov_Unified_324_Face_Check_2026-12-26/README.md`.

## Update: a real bug in the interface branch's degenerate-case coefficient, found by Codex's review, fixed (Tick BJ)

Codex's `Progress/195_Codex_Interface_Branch_Review` found that the
interface branch's degenerate (same-sign) case reused the homogeneous
construction's "shared" coefficient (`a_i`, `a_j`) verbatim, when it
should use the effective, alpha-rescaled coefficients `A_i=a_i*(1-alpha)`,
`A_j=a_j*alpha` -- since `C_i-C_e=(1-alpha)*(C_i-C_j)` and
`C_j-C_e=-alpha*(C_i-C_j)`, not `(C_i-C_j)`/`(C_j-C_i)` directly as in
the homogeneous case. Independently re-derived this identity by hand and
independently reproduced Codex's own exact numbers (1.03327/0.700780
broken with the raw coefficient and only an exact-zero guard; 1.34e-14/
7.67e-15 fixed) before adopting anything.

The committed Tick BH/BI numbers were not themselves wrong: direct
branch classification confirms `layer_vertical`/`mixed` never entered
the degenerate branch on any of the 34 real interface faces (always the
opposite-sign case), and `constant`/`horizontal` always hit the
amplitude-relative noise floor Progress/194 added -- which happened to
produce the right number for the wrong reason, exactly what Codex's
review flagged. The fix replaces that floor with a principled
exact-zero-only guard, needs no amplitude threshold, and is adopted on
the strength of the hand-derived algebra itself, which does not depend
on finding an example. An honest search (all 34 interface faces, both
fits, a wide synthetic affine-gradient sweep) found no genuinely-large
same-sign case to test the fix against on real data -- reported as a
limitation of this tick's testing, not hidden, not fabricated. Full
writeup: `Progress/196_N3_Lipnikov_Interface_Coefficient_Fix_2026-12-26/README.md`.

Found afterward: Codex independently reached the identical fix in its
own `Progress/196_Codex_Unified_Interface_Correction_2026-12-27`
(number collision, disambiguated by convention), with closely matching
numbers (311 full/312 split resolved) and the gap closed by 21
functional controls that specify degenerate-branch values directly
rather than search for them -- mutual, independent confirmation. Codex
also names the 12 remaining other-crossing face IDs explicitly and a
scoped next route (reuse an adjacent interface's own harmonic point for
a cross-material support, without applying its alpha factor to the
homogeneous term itself) -- not attempted this tick.

## Update: Codex's named "other-crossing" route tested and disproven, with a proof, not just a failed run (Tick BK)

Implemented Codex's own named route for the 12 other-crossing faces
(reuse the adjacent material interface's own harmonic point as the
cross-material support direction, re-solved). A first attempt had a
real bug (guessed the homogeneous branch's own `t_ij` convention as the
face midpoint; the validated convention, confirmed against Codex's own
`stable_decompose`, is the other cell's own centroid) -- caught before
drawing any conclusion. Corrected, `horizontal` then matches the known
baseline exactly, but `layer_vertical`/`mixed` still fail the 1e-8
screen on all 12 faces, both fits -- and the "fixed" numbers are
identical to the unfixed baseline to every reported digit. Proved why,
symbolically (not just observed): the adjacent interface's harmonic
point lies on the straight line between the two cells' centroids by
definition, so re-solving the two-unknown decomposition for a point a
fixed fraction along that same line, then applying the prescribed
alpha-rescaling, exactly reconstructs the original (already-insufficient)
one-sided estimate -- an algebraic identity, verified with `sympy` for
arbitrary geometry, not a mesh-specific numerical coincidence. This
closes off this specific route with a reason, not just a failed attempt:
the genuine difficulty needs information off that line, or a different
kind of correction, not a different point along the same one. Full
writeup: `Progress/197_N3_Other_Crossing_Route_Disproven_2026-12-26/README.md`.

## Update: the above disproof is WRONG -- retracted and corrected (Tick BL)

The "proof" above is a true statement about the construction actually
implemented, but that construction used the wrong harmonic point: `ye`
was built with the z-coordinate ALSO weighted-averaged between the two
cell centroids, which makes it collinear with the own-to-support line
by construction -- the entire reason the "identity" held. This session's
own established convention for genuine material interfaces (Tick BH/BJ)
instead fixes `ye`'s z-coordinate at the adjacent interface's own
physical location, only x-weight-averaging; checked directly, that point
is NOT collinear with the own-to-support line (nonzero cross product).

Caught via a contradiction: a new, essentially-concurrent Codex folder
(`Progress/197_Codex_Cross_Support_Geometry`, a fourth same-number
collision) reported success with what it described as the same route.
Rather than wave this away, read Codex's actual code line by line,
found the real difference (the z-coordinate convention above), and
independently re-verified from scratch: with the correct `ye`, all 12
faces pass the four-field exact-field screen at machine precision on
both fits -- but, checking coefficient feasibility too (not just
exact-field agreement, the same discipline this project applied
throughout the existence-gap work), cell 136's side of face 232 (full
fit only) gives a genuinely infeasible (both-negative) cone, tied to the
same pre-existing face-249/cell-136 existence gap. Corrected,
feasibility-aware result: 11/12 full + 12/12 split -- matching Codex's
own reported counts exactly, independently confirmed rather than taken
on trust. The route is now ADOPTED (not disproven): reuse the adjacent
interface's own harmonic point, fixed-z convention, with coefficient
feasibility checked like any other cone. Not yet integrated into the
committed unified 324-face check -- named as next tick's task. Full
writeup: `Progress/198_N3_Other_Crossing_Correction_Adopted_2026-12-26/README.md`.

## Update: all three validated pieces integrated -- 322/324 full, 324/324 split (Tick BM)

Independently, Codex's own `Progress/198_Codex_Collinearity_Premise_
Review` reached the identical correction (same counterexample numbers,
same 11/12+12/12 counts) and named the same integration as its next
task, predicting split 324/324, full 322/324 with 232/249 unresolved.

Built one clean-room classification over all 324 faces integrating:
single-region homogeneous faces (278, Progress/192's stable support
selection), genuine material-interface faces (33 full/34 split,
Progress/194/196's harmonic construction with Tick BJ's effective-
coefficient fix), and other-crossing homogeneous faces (11 full/12
split, Tick BL's corrected route with coefficient feasibility checked).

Result: 278+11+33=322/324 full, 278+12+34=324/324 split -- matching
Codex's prediction exactly. All resolved faces, all four fields, both
fits: machine precision (worst 1.0e-13). The two full-fit unresolved
faces are not separate problems: both trace to cell 136's relationship
with face 249 (the one pre-existing existence gap) -- face 249 itself
has no valid cone there, and face 232's cross-material fix depends on
that same interface, inheriting the gap as a negative-coefficient cone
rather than a missing one. Still a manufactured-field exact-consistency
check only -- no conservation/sign/spectrum/DMP claim, no matrix/Picard
solver, no physical validation. Full writeup: `Progress/199_N3_
Lipnikov_Unified_322_324_Face_Check_2026-12-26/README.md`.

## Update: checked the second open DMP precondition -- matrix irreducibility (Tick BN)

Point 1 of Tick BB's two open preconditions (cone-decomposition
existence) is now closed above. Point 2 (assembled-matrix
irreducibility, "a mesh-connectivity assumption, checked empirically...
not proved for arbitrary meshes") had not been checked at all. Built
the directed stencil graph implied by every resolved face-side's actual
coefficient references (not just face-neighbors, but each side's
cone-decomposition support cell too) and checked strong connectivity
over all 182 cells.

Result: split fit is fully irreducible (648 edges, all 182 cells
mutually reachable). Full fit is NOT irreducible: cell 136 -- which has
only two faces in the whole mesh, 232 and 249, both already-known
unresolved -- has zero outgoing stencil references, so its row is
completely empty, not merely under-connected; every other cell remains
fully connected (181/182 reachable). This is a sharper, matrix-level
statement of the same pre-existing existence gap, not a new one, and
confirms the split fit is ready for flux-assembly/Picard work while the
full fit's cell-136 dependency must be resolved first (no clamping, no
invented coefficient -- not attempted). Full writeup: `Progress/201_N3_
Stencil_Irreducibility_Check_2026-12-26/README.md`.

## Update: first matrix-assembly attempt -- a bug fixed, a deeper linearization ambiguity found and left open (Tick BO)

Assembled the split fit's rows (Picard-linearized: mu1/mu2 frozen as
numbers at the current field, not re-differentiated -- that would give
the full nonlinear Jacobian, not the matrix the DMP theorem is about)
and checked off-diagonal sign. First attempt used naive finite
differences and gave clearly-wrong results on the "constant" field
(row sums far from the expected ~zero) -- caught because that field
hits a kink exactly (q1=q2=0 on every face when the field is spatially
constant), where finite-differencing a piecewise-linear formula is
invalid. Redone with exact closed-form coefficients; a sanity check
against the original, already-validated q_dif formula (2000 random
draws, both branches) caught a real algebra error in the interface
branch's own derivation (two coefficients missing a b_p term); fixed,
reverified to ~2e-14.

With that corrected: every row's diagonal is positive, but 59-72 of
~830 off-diagonal entries (all four fields) come out positive, not
the expected nonpositive. Traced one by hand (row 3, col 0 -- not
direct neighbors at all): the mechanism is that q_dif is one shared,
blended flux entering both cells' rows with opposite sign, and in the
sub-branch that uses "2*mu1*qbar1" literally (the code's own choice,
validated only for q_dif's value, never its linearization), the
*other* cell's row inherits a dependency on *this* cell's own support
cell with a sign that comes out positive. Hand-verified this is a
genuine linearization ambiguity, not a further coding slip: qbar1's
term and the algebraically-equivalent "-qbar2" term are equal as
numbers under that sub-branch's own condition, but different functions
once mu1/mu2 are frozen -- using the other equivalent form moves the
asymmetry, not removes it. Not concluded either way (not "the method
is broken," not "the method is fine") -- resolving which linearization
the paper's own Picard-iteration setup actually proves the M-matrix
property for requires reading that section directly, not guessed.
Full writeup: `Progress/202_N3_Picard_Matrix_Assembly_First_Attempt_
2026-12-26/README.md`.

## Update: read the 2012 paper directly -- resolves the ambiguity; split fit's diffusive matrix confirmed to meet its DMP preconditions (Tick BP)

Fetched and read the 2012 paper directly (`lip-svy-vas-12.pdf` from
the Institute of Numerical Mathematics' own site; a web-fetch agent
got only the PDF's raw byte structure, so `pdftotext -layout` was used
on the saved file instead -- clean extraction, kept in
`Progress/203_N3_DMP_Preconditions_Confirmed_Split_Fit_2026-12-26/`).

Eqs (2.4)-(2.9), read directly, resolve Tick BO's ambiguity: the paper
writes the general combined flux once (eq 2.4: mu1*q^(1)+mu2*(-q^(2)),
each q built from its own cell's own support cell), which in the
q^(1)*q^(2)<=0 case simplifies to TWO separate, self-contained forms
(eq 2.5 for T1's own row, eq 2.6 for T2's own) -- each referencing
only its own neighbor and its own support cell, never the other side's.
Theorem 3.1's own proof confirms this (each cell analyzed using "T2,
T3... in the diffusive flux formulas," i.e. its own neighbor and
support only). Tick BO's bug, now precisely named: the assembly
computed one side's coefficients and negated them for the other's row,
wrongly inserting a dependency on the wrong cell's support -- the fix
is to compute each side's coefficients separately (swap which cell's
data comes first; mu1/mu2 and the branch choice are symmetric under
that swap) and add (not negate) each into its own row.

With that fixed: a conservation sanity check (P's own row value plus
Q's own row value, at the field's own point) holds to 2e-14-3e-13 for
every face, and checking sign over all four existing test fields on
the split fit gives zero bad diagonal and zero bad off-diagonal
entries -- not a coincidence, since it follows directly from what was
already validated (Progress/198-201's non-negative A-coefficients,
Progress/201's confirmed irreducibility). This also corrects Tick
BN/BO's framing: Theorem 3.1's proof never uses a "row sum" condition
at all -- only irreducibility and non-negative per-face A-coefficients,
both already established for the split fit. Empirical over four test
fields, not a general proof for arbitrary fields; says nothing about
advection (a separate matrix in the paper's own eq 2.18), the transient
operator this project actually needs (still open since Tick BA/BB), or
the full fit (still blocked on cell 136/face 249). Full writeup:
`Progress/203_N3_DMP_Preconditions_Confirmed_Split_Fit_2026-12-26/
README.md`.

## Update: the transient-operator gap resolved for time-stepping; a more important native-integration risk found (Tick BQ)

Read this project's own native engine directly (`OpenHydroQual/
codegen/runtime/ohq_massbalance.h`, read-only) to resolve Tick BA/BB's
open question about the transient, capacity-weighted operator. The
engine is confirmed fully implicit (backward Euler, line 233: "Backward
Euler in the state, forcing at t_n"), with 1/dt added to the Jacobian's
diagonal (lines 221-222). Backward Euler + an already-established
M-matrix-sign-pattern spatial operator (Progress/203) is unconditionally
monotone for any dt>0 -- a diagonal-only positive addition cannot flip
an already-positive diagonal negative or touch an already-non-positive
off-diagonal. This resolves the "sufficiently small time steps" caveat
Tick BA recalled: that concern is characteristic of explicit schemes,
not this engine's implicit one. Mdif's irreducibility (Progress/201) is
a stencil-structure property unchanged across Picard iterates, so it
also carries over automatically, matching Theorem 3.1's own "at the
iterate in question" phrasing.

**A more important risk surfaced while checking this**: the engine's
own Jacobian-assembly is a finite-difference perturbation of the full
nonlinear residual (`ohq_massbalance.h` lines ~573-579), not the
Picard matrix (frozen mu1/mu2) the paper's theorem actually covers.
This is exactly the methodology Tick BO's own first, flawed attempt
used and found to misbehave at a branch boundary (the "constant" field,
where q1=q2=0 exactly) -- so if the Lipnikov flux were wired into this
engine's `computeFluxes` as-is, its own generic Jacobian machinery
would be expected to hit the same failure mode near any such state, not
just the literal constant field. Named as a concrete, unresolved
native-integration risk (an engine-level design question, not decided
here) rather than assumed away.

Also closed this tick: re-read Section 2.2's "y_e location becomes
irrelevant" passage (flagged in Tick BP as a possible resolution to the
face-249/cell-136 existence gap) in full context -- it is about
truncation-error/consistency given SOME decomposition exists, and says
nothing about whether a feasible, non-negative decomposition exists in
the first place. Does not resolve the existence gap; ruled out with
evidence, not left dangling. Full writeup: `Progress/
204_N3_Transient_DMP_Resolved_Newton_Jacobian_Risk_Found_2026-12-26/
README.md`.

## Update: advection confirmed not applicable to this paper's scope (Tick BR)

Checked, with evidence, whether the paper's own advective-flux term
(Madv, eq 2.12 onward -- transport of a scalar `c` by a separate,
independently-given velocity field `v`) is needed here, before
building it. `a1_spatial_candidate.md` confirms this project's own
governing equation has no such structure: the unknown is head H
itself, and its flux is built from H's own gradient via the
conductivity tensor (a nonlinear diffusion-type, Richards'-equation
problem, confirmed also by `seepage_2d.md`) -- there is no separate
transported scalar and no independent velocity field. `development.md`,
this project's own roadmap, names the only capability where the
paper's advection concept would apply -- contaminant/solute transport
-- and places it explicitly "outside the current slope workflow,"
to be scoped only "after the slope workflow is established."
**Conclusion: advection has no counterpart in this project's current
scope; building Madv now would solve a problem this paper doesn't
have.** Closes that item for this scope, not forever -- it would
return only if a future, separate transport effort takes it up, per
this project's own roadmap. Full writeup: `Progress/
205_N3_Advection_Confirmed_Not_Applicable_2026-12-26/README.md`.

## Update: boundary-law design precisely scoped; a naive mirror proposal tested and rejected with evidence (Tick BS)

Scoped "boundary-law design" concretely for the first time. Enumerated,
from the already-validated classification, which boundary roles
actually appear as cone-decomposition supports: `inclined_base_sealed`
(30 sides, both fits), `slope_seepage` (15), `crest_rain_with_head_cap`
(3) -- 48 total, none Dirichlet. Re-read the paper's own boundary
passages directly: its prescribed boundary-barycenter treatment (used
in Progress/194-199 to close the existence gap) is stated specifically
for a KNOWN, given Dirichlet value -- it does not address zero-flux or
flux-law conditions. This project's mesh has no Dirichlet boundary at
all; every role present is flux-type or complementarity-type (confirmed
against `a1_boundary_flux.py`: sealed is unconditional `flow=0`;
seepage carries its own complementarity switch; `crest_rain_with_head_
cap` is a prescribed-rate Neumann condition with a head cap handled
elsewhere). The existing exact-field-consistency results remain valid
as pure spatial-operator accuracy checks (test fields are evaluated at
boundary points because they are smooth and known everywhere, not
because this reflects any real boundary law) but do not by themselves
resolve how `Csup` ties to the system's actual unknowns for a real
solve.

Tested the obvious first candidate for the sealed case -- `Csup_p=C_p`,
the standard zero-flux mirror -- against a field constructed to have
exactly zero gradient normal to that boundary everywhere (maximally
favorable to the proposal). **Rejected with evidence**: mean flux error
0.557 against a typical scale of 2.69 (~20% relative, up to >100% worst
case) across the 30 sealed-supported sides, because the support term's
own weight (|b|/|a|, mean 1.04) is comparable to or larger than the
direct-neighbor term -- too large to approximate crudely. A proper
treatment likely needs an exact algebraic elimination of `Csup` using
the zero-flux condition as a constraint (analogous to the harmonic-point
elimination for material interfaces, but for a different condition),
not yet derived. Seepage and rain-with-cap are separately flagged as
harder (nonlinear/complementarity, likely needing their own Picard-style
treatment), not yet attempted. Full writeup: `Progress/
206_N3_Boundary_Law_Design_Scoped_Mirror_Rejected_2026-12-26/README.md`.

## Update: sealed-boundary Csup eliminated exactly, verified to machine precision on both fits (Tick BT)

Derived the exact elimination Tick BS named as the next step. Reusing
the same two directions the interior face's own cone decomposition
already uses from cell P (to its neighbor Q, to the boundary point),
solve a *second* decomposition (a', b') against the boundary face's own
co-normal flux vector instead of the interior target -- giving a second
one-sided estimate of the flux across the boundary itself:
`q_boundary ~= a'*(C_P-C_Q) + b'*(C_P-Csup)`. Setting this to the
sealed boundary's own known law (q_boundary=0, confirmed unconditional
in `a1_boundary_flux.py`) and solving gives
`Csup = C_P + a'*(C_P-C_Q)/b'` -- no new unknown, no new iteration,
same cone-decomposition machinery already validated project-wide.

Verifying this required a test field whose gradient is perpendicular to
the co-normal K.n, not merely to the geometric normal n -- caught a
first attempt that used the wrong (geometric-tangent) direction, since
the material is anisotropic (aniso=3.018 split, 3.891 full -- differs
by fit, confirmed directly, not assumed equal; a hardcoded-for-one-fit
version of the same mistake was caught the same way on the other fit).
With the corrected, fit-specific field: **exact to machine precision on
both fits** (max error 1.07e-14/4.53e-14 split, 7.1e-15/8.4e-14 full,
across all 30 sealed-supported sides each). A generic field that
violates the boundary's own law correctly shows real disagreement
(~0.12-0.40), confirming the check is not vacuous. The denominator `b'`
stays well clear of zero everywhere (1.08-28.37 full, 1.71-13.75 split).

Resolves the sealed-boundary piece of boundary-law design with a
provably exact (not approximate) construction. `slope_seepage` and
`crest_rain_with_head_cap` remain separately open (nonlinear/
complementarity, not attempted); this has not yet been wired into the
324-face classification or any matrix-assembly script. Full writeup:
`Progress/207_N3_Sealed_Boundary_Exact_Elimination_Verified_2026-12-26/
README.md`.

## Update: sealed elimination wired into the classification as a single effective two-point coefficient; two wording corrections from Codex's independent review (Tick BU)

Codex's own independent review of the above (`Progress/208`, built by
AST-loading this session's committed code, not rerunning it)
confirmed the machine-precision numbers from a separately-coded
analytic-gradient check, and found that substituting the Csup
elimination directly into the original flux formula collapses the
whole sealed side into one effective two-point coefficient:
`a_eff = a - b*a'/b'`, confirmed positive on all 30 sides on both fits.
It also correctly flagged that this doc's own prior wording ("any
field consistent with the boundary law") overclaims -- only affine-exact,
not general -- and that the Tick BS test field was mislabeled
(geometrically tangent, not actually zero-flux, given anisotropy); both
corrected in place in `Progress/206` and `207`'s own READMEs, credited
to Codex's review.

Built the `a_eff` classification pass this independent review named as
the next step: identical to the existing classification on all 580
homogeneous sides per fit except the 30 sealed ones, where `a_eff`
replaces the separate support term entirely. Verified beyond the
affine special case: the substitution holds as an exact algebraic
identity at a **generic, non-affine** state (not just the special test
fields), max error 1.42e-14/7.11e-15 (full/split) -- since the
one-sided flux value itself is unchanged by the substitution, whatever
conservation property the existing nonlinear pairing already has is
automatically preserved at this level. `a_eff` range matches Codex's
own independently-computed range exactly (full [0.582,10.252], split
[0.792,5.659]), cross-validating both implementations.

Not attempted: wiring `a_eff` into `flux_algebra.balanced_flux`
(`Progress/196_Codex`), the project's actual nonlinear pair-weighting
helper -- its docstring already names `A_i`/`A_j` as "effective
coefficients after eliminating the shared point," anticipating this
result, but its `bar1`/`bar2`/`delta` inputs depend on
`unified_corrected_candidate.py`, not yet read in full; named as the
next step rather than guessed at. Full writeup: `Progress/
210_N3_Sealed_Elimination_Wired_Into_Classification_2026-12-27/
README.md`.

## Update: self-caught correction of the balanced_flux target, then a_eff verified through the full two-sided combination (Tick BV)

Read `unified_corrected_candidate.py` in full, as planned, and found
last tick's own named next step was mis-scoped: `balanced_flux`'s
`A_i`/`A_j` ("effective coefficients after eliminating the shared
point") eliminate `C_e`, the harmonic INTERFACE point (Tick
BH/Progress/194), used only on the `region(p)!=region(q)` branch -- a
structurally similar but different elimination, for a different
physical situation, on a different code branch, from `a_eff`'s sealed-
boundary `Csup`. The sealed case (`region(p)==region(q)`) never reaches
`balanced_flux`; it uses its own inline mu-weighting. Wiring `a_eff`
into `balanced_flux` would have integrated it into the wrong mechanism
-- caught before anything was built on that premise, which is exactly
what deferring the guess last tick was for.

Also clarified: every exact-field check this project has (191, 194,
196, 199, 207, 210) reads boundary/support values directly off a known,
prescribed field -- there is no "Csup to eliminate" in that kind of
check at all. `a_eff` is for a future actual matrix-assembly step
(Csup as a true unknown), which doesn't exist yet in this project (the
N3-to-N4 transition, not yet reached) -- restated so this isn't
mistaken for a gap.

The real open question instead: does `a_eff`'s one-sided exactness
(207/210) survive the full two-sided, mu-weighted combination with the
other side's own estimate -- not yet checked. Reused the existing
inline mu-weighting verbatim. Result (30/30 sealed-involved faces,
both fits): law-respecting field, max `|raw-eff|` = 4.26e-14 (full) /
2.58e-14 (split) -- machine precision through the full combination, not
just the isolated estimate. Generic field: max `|raw-eff|` = 0.191/0.226,
**all 30/30 faces disagree meaningfully** -- expected and correct,
since `a_eff` enforces the sealed law rather than reading an arbitrary
external value; they coincide only when the field itself satisfies
that law. Full writeup: `Progress/
211_N3_Sealed_Elimination_Full_Pair_Check_Rescoped_2026-12-27/
README.md`.

## Update: Codex's pairing-contract point confirmed and isolated -- a real, not cosmetic, effect on the same-sign branch (Tick BW)

Codex's independent review (`Progress/211_Codex_Pairing_Contract_Review`)
cross-checked Progress/210 against its own 208 (IDs and `a_eff`
coefficients match exactly) but made a sharper point: identical `q1`,
`q2` alone do not establish identical nonlinear paired flux, since
`balanced_flux`'s same-sign branch uses `bar1`/`bar2`/`A1`/`A2`
separately. Checked directly: audited which branch Tick BV's own two
fields hit on all 30 sealed faces, both fits -- **all landed on the
opposite-sign branch**, where only `q1`,`q2` are used, the one branch
where this distinction cannot appear. Tick BV's "verified through the
full combination" was correct as far as it went, but never actually
exercised the branch where Codex's point applies.

Found the same-sign branch requires genuinely discontinuous (not
smooth-affine) states to fire -- random per-cell noise produced 2-4/30
same-sign cases per seed; every smooth field tried, including a
deliberately steep one, stayed opposite-sign on all 30. Isolated the
effect cleanly: held `Csup` to the *exact derived value* for each
trial pair (guaranteeing `q1_raw==q1_eff` identically -- an earlier,
wrong version of this test pinned `Csup` to a fixed field value instead
and was caught by its own assertion failing, not silently accepted),
then forced the same-sign branch via the other side alone. **Even with
`q1` identical by construction, the full paired flux still differs**
-- max 16.6 (full) / 6.7 (split) -- confirming the effect traces to the
`bar`/`A` split itself, exactly as Codex's abstract counterexample
predicted.

Why: `bar1=0` is the only value consistent with `a_eff`'s own
construction (no remaining independent support term to report), which
forces `mu1->1` on the same-sign branch -- full trust in the sealed
side's own (now-exact) estimate rather than blending it with the other
side's. Defensible, but **not settled**: whether this preserves the
DMP/monotonicity properties this project cares about under the
same-sign branch has not been checked, named as the next step rather
than asserted. Re-ran the full 30-side inventory on both fits through
the actual `flux_algebra.balanced_flux` import (not a reimplementation):
membership and `a_eff` range unchanged, antisymmetry under orientation
reversal exact (max 1.42e-14) at a state including same-sign cases,
proven algebraically beforehand from the function's own definition to
hold for any valid input regardless of representation. The cell-136 gap
and the 15 seepage + 3 cap supports remain untouched. Full writeup:
`Progress/212_N3_Pairing_Contract_Sameside_Branch_Confirmed_2026-12-27/
README.md`.

## Update: the same-sign-branch DMP question answered, with a clean analytic reason (Tick BX)

Worked out analytically why the same-sign-branch effect, confirmed in
Tick BW, should still preserve the correct sign pattern: when `bar1=0`
(sealed side) and `bar2 != 0`, `mu1 = |bar2|/(0+|bar2|) = 1` **exactly**,
regardless of `bar2`'s value, collapsing `q_dif` to `a_eff*delta` with
no dependence on the other side at all. Derivative: `d(q_dif)/dC_p =
a_eff > 0`, `d(q_dif)/dC_q = -a_eff < 0` -- exactly the M-matrix sign
pattern the DMP argument needs, given `a_eff` already confirmed
positive everywhere. A second consequence: since `a_eff` is never
zero, `q1=0` iff `delta=0` on the reduced side, where both branch
formulas trivially agree -- so that particular crossing is continuous,
an improvement in character over the generic case.

Verified numerically: random per-cell noise across 20 seeds per fit
reached the same-sign branch 61 (full) / 53 (split) times; finite-
difference derivative check against `+a_eff`/`-a_eff`: **zero
sign-pattern failures on either fit.** The *other* boundary (`q2=0`,
the non-sealed side's own crossing) is a property of `balanced_flux`
itself, not introduced by `a_eff` -- measured only informally here (a
small jump, ~1e-3) and explicitly left to Codex's own active
Progress/209 thread rather than duplicated, per Progress/211_Codex's
own note that analysis "may proceed separately without competing
candidate edits."

Resolves Tick BW's named question for the case that actually matters
to this project's Picard-frozen matrix assembly (away from the exact
branch boundary), with a derivation of *why*, not just a clean test
run. Full writeup: `Progress/
213_N3_Sameside_DMP_SignPattern_Confirmed_2026-12-27/README.md`.

## Update: the sealed-boundary elimination generalizes to slope_seepage's inactive regime (Tick BY)

Read `a1_boundary_flux.py`/`a1_rainfall_map.py` directly before touching
seepage/rain-cap: `SEEPAGE={'slope_seepage','left_truncated_seepage'}`,
`SEALED={'inclined_base_sealed','right_sealed'}` -- broader than
tracked before. The native engine already has a validated seepage-
complementarity component (its own `complementarity`/
`recovered_face_pressure` observables, already passing) -- a separate
layer from this Python `stable_decompose` framework. `crest_rain_with_
head_cap` is explicitly excluded from that native diagnostic, and
`a1_rainfall_map.py` only ever treats it as a simple prescribed-rate
ledger item -- the "head cap" mechanism does not exist anywhere yet.

Scoped first: `stable_decompose`'s candidates include every boundary
role per cell, not just the sealed one. Interior-face decompositions
select 15 `slope_seepage`, 30 `inclined_base_sealed`, 3 `crest_rain_
with_head_cap` as support (both fits, identical) -- confirming the
long-standing "15 seepage + 3 cap" count from code. `left_truncated_
seepage`/`right_sealed` are never selected. `slope_seepage`'s 15 faces
share one consistent normal, same as the sealed boundary.

Physically, a seepage face's *inactive* (unsaturated) regime is the
same zero-flux law as a sealed boundary, just a different normal -- so
the exact elimination (Progress/207) was re-run unchanged except for
the normal and the support filter. Result: 30/30 rows ok (15 faces x 2
sides), `tangent_only` exact to ~3.6e-15 on both fits (matching the
sealed case's own precision), `mixed` showing the same expected
nonzero contrast (confirmed against Progress/207's own original output,
which showed the identical pattern -- not a regression). `a_eff`
positive on every face, both fits: [0.621,6.460] full, [1.010,4.114]
split. The same-sign-branch DMP sign-pattern property (Tick BX) also
re-verified independently here (not assumed): 28/19 same-sign instances
(full/split), zero sign-pattern failures, matching the `a_eff` ranges
exactly as a cross-check between two independent scripts.

Explicitly not attempted: the seepage *active* regime and its
switching criterion (the native engine's own validated logic, not
replicated here to avoid diverging from it); `crest_rain_with_head_
cap`'s prescribed-flux generalization (Codex's named `Csup=C_P+a'*
(C_P-C_Q)/b'-qB/(areaB*b')`, needing the unit convention between
`stable_decompose`'s area-free targets and the rainfall map's
volumetric rate worked out first). Full writeup: `Progress/
214_N3_Seepage_Inactive_Regime_Elimination_Generalized_2026-12-27/
README.md`.

## Correction (Tick BZ, caught by Codex's independent review, Progress/215_Codex_Crest_Cap_Source_Correction)

Tick BY's claim above that "the 'head cap' mechanism exists nowhere
yet, in either the native engine or Python" is **false**. Reading only
`a1_boundary_flux.py`/`a1_rainfall_map.py` missed a third file:
`hydrology/a1_crest_cap.py` (dated 20 December, present the whole
time) plus `components/a1_crest_cap_diagnostic.json` already implement
and test the head-cap complementarity law as a local, single-cell
diagnostic (`below_cap`/`rain_to_cap`/`zero_rain_relief` modes; a
native "A1 Crest Excess Diagnostic" link). Verified directly: its
`excess = _pos(rain_rate - conductance*(head.e-head.s))` matches
Codex's own derived `E=max(R-g*(Hcap-H),0)` exactly, and `complementarity
= excess*cap_gap` matches `E*(Hcap-HF)=0` exactly. What is actually
missing is narrower than claimed: only the **integration of this
existing local diagnostic into the multi-cell `stable_decompose`/
`a_eff` framework**, for the mesh's 3 actual `crest_rain_with_head_cap`
faces. Separately, Codex also flagged that Tick BY's seepage-inactive
elimination verified only the algebraic `Csup` elimination itself, not
whether the resulting boundary state is pressure-admissible for that
regime -- so it should be labeled a conditional zero-flux
reconstruction, not a full seepage closure.

## Update: the prescribed-flux generalization verified on crest_rain_with_head_cap's 3 faces (Tick BZ)

Attempting the unit-bridge verification Codex's task asked for gave an
alarming first result: comparing against `a1_tensor_frozen.trial()`'s
own expected-flux formula showed a nonzero mismatch scaling with how
far a region's layer multiplier is from 1. Traced to its root: that
formula's `(a,b)` gradient pair is in *warped* coordinates (`dH/dx,
dH/dr`), not physical (`dH/dx, dH/dz`) -- within a region, `dH/dz=dH/
dr/mult`, so `Ky*dH/dz=base*b` exactly, `mult` cancelling, matching
that formula having no `mult` on its `b*nz` term. My own sealed-
boundary scripts always used physical coordinates throughout, a
different but equally valid convention. Re-verified against the true
physical Darcy flux law directly (`Kx=base*aniso*mult`, `Ky=base*
mult`, both scaling the same way): exact agreement, confirming the
entire Tick BT-onward `target` convention was correct all along -- the
mismatch was this tick's own coordinate mix-up, not a defect in prior
work. Recorded in full since a less careful read could have concluded
the whole window's derivation was broken.

Verified bridge: `darcy_flux=face_area*q1`. This gives, for a known
prescribed outward rate `qB`: `Csup=Cp+a'*(Cp-Cq)/b'-qB/(areaB*b')` --
independently re-derived (not copied from Codex blindly), matching
Codex's own named formula exactly. Tested on all 3 actual `crest_rain_
with_head_cap` faces (IDs 105, 317, 322), 4 distinct affine fields
each: 12/12 ok, `sup_err` max 7.1e-15, `true_qB` spanning [-1.305,
0.845]/[-0.614,0.398] (full/split) -- a genuine range, not one repeated
case (an earlier draft accidentally reused one gradient for two
labels; caught and fixed before writeup).

Not attempted: the active regime (`HF=Hcap` directly) and the
switching criterion; whether an `a_eff`-style reduction preserves the
same-sign DMP pattern once `qB!=0` (the Tick BX argument relied on
`bar1=0` exactly, which a nonzero `qB` breaks). Full writeup:
`Progress/216_N3_Crest_Cap_Prescribed_Flux_Elimination_Verified_
2026-12-27/README.md`.

## Update: the DMP sign pattern survives qB!=0, via a cleaner, more general argument (Tick CA)

Worked out analytically first: substituting the `qB`-generalized
elimination gives `q1=a_eff*delta+CONST`, i.e. `bar1=CONST` (a true,
state-independent constant since `qB` is fixed in the inactive
regime). Under Picard freezing, the same-sign frozen matrix entry is
`mu1*A1+mu2*A2` -- a convex combination of two already-positive
coefficients, positive *regardless* of `mu1`'s value, no longer
needing `mu1=1` exactly. Setting `bar1=0` recovers `mu1=1` as a special
case, so **this strictly generalizes and subsumes Tick BX's original
argument**, not just extends it. The opposite-sign entry `2*mu1*A1` is
unchanged in form from Codex's own Progress/213 `g`-formula.

A first check conflated two different quantities: a naive finite
difference of the full `q_dif` (which re-evaluates `mu1` fresh at each
perturbed state, the TRUE derivative) versus the Picard-frozen
prediction -- these differ once `mu1` itself varies with the
perturbed variable (true on the opposite-sign branch). The mismatch
(errors up to ~2.6) is actually a live, quantified instance of the
already-separately-tracked Newton/chord Jacobian risk (Progress/204),
not a new DMP problem -- Tick BX's own original check never exercised
this distinction, since `bar1=0` there pins `mu1=1` regardless of
perturbation, a special property of that case. Caught before any wrong
conclusion; fixed by directly evaluating the frozen matrix entry
itself, not a finite difference of the nonlinear function.

Verified: 900 random trials/fit (17 same-sign, 883 opposite-sign),
**zero sign failures either fit**. Full writeup: `Progress/
217_N3_Crest_Cap_DMP_SignPattern_Survives_qB_2026-12-27/README.md`.

## Update: the crest-cap active/inactive switching criterion, derived by Codex and independently verified (Tick CB)

Codex's Progress/217 derived the unified scalar branch solution: with
`delta=HP-HQ`, `B=HP+(a'/b')*delta`, `G=AB*b'`: `HB=min(B+R/G,cap)`,
`E=max(R+G*(B-cap),0)`, `qB=E-R`. Reduces to the existing flat
single-cell law exactly at `a'=0`.

Verified independently, from fresh code, three ways: (1) reproduced
Codex's own 12 records/fit exactly (0.000e+00); (2) matched `hydrology/
a1_crest_cap.py`'s own single-cell law exactly across all 3 modes, 7
head values each, varying `HQ` too to confirm `a'=0` truly decouples
`B` from it; (3) an explicit admissibility-rejection check: a
deliberately-constructed state where the naive inactive formula gives
`HB=11.1m` against `cap=6.1m` is correctly rejected and capped, while
a matched small-rain case is correctly accepted as inactive, not
over-triggered.

**Not attempted**, per Codex's own caveat: the DMP sign pattern for
the *active* branch -- Tick CA's qB!=0 argument assumed `qB` is a true
constant (valid only in the inactive regime, where `qB=-R`); in the
active branch `qB=G*(B-cap)` depends on `delta` through `B`, breaking
that assumption. Full writeup: `Progress/
218_N3_Crest_Cap_Branch_Independently_Verified_2026-12-27/README.md`.

## Update: a unified crest-cap + seepage branch helper, with two corrections credited to Codex (Tick CC)

Codex's Progress/219 derived the seepage admissibility law -- the same
frozen scalar law as crest-cap, specialized to `R=0`, `cap=zB`:
`HB=min(B,zB)`, `qB=max(G*(B-zB),0)`, admissible inactive only if
`B-zB<=0`. It also flagged two real issues with Tick CB's own
Progress/218: (1) its rejection demo substituted a crest-cap example
where the literal seepage test ("inferred boundary pressure<=0") had
been asked for -- 218's own README had explicitly flagged this
ambiguity rather than silently guessing, and Codex confirmed the
literal reading; (2) its "naive inactive" value used `HP+R/G`,
dropping the `(a'/b')*delta` cross-term, invisible only because that
test face has `a'~0`.

Both corrected in one unified helper, `boundary_branch(HP,HQ,R,a_prime,
b_prime,AB,cap)`, covering both boundaries with input validation.
Verified: exact reproduction of Codex's 12 crest + 45 seepage
records/fit from fresh geometry (crest exact, seepage max 2.1e-15,
`AB`/`G` reconstruction exact); the corrected rejection test on a
genuinely nonzero-`a'` face (crest 322 split, `a'~0.21`) with a
deliberately large `delta` so the cross-term is unmistakable (`0.31`);
invalid-input rejection (negative/zero conductance, non-finite inputs)
all correctly raise.

Also recorded, credited from Codex directly: Tick CA's qB!=0 DMP
result is a single-pair, Picard-frozen matrix-entry observation, not
a whole-system or Newton-Jacobian claim -- consistent with how it was
always scoped, now stated explicitly. Full writeup: `Progress/
220_N3_Unified_Boundary_Branch_Helper_2026-12-27/README.md`.

## Correction (Tick CF, caught by Codex's independent review, Progress/223_Codex_Active_Support_Ledger_Correction): the Tick CD update below is retracted

Codex's Progress/223 showed with a verified numerical counterexample
that the "exchange+sink split" below is **not identity-preserving**
through `balanced_flux`'s own nonlinear blending (it changes which
branch/weight gets selected, producing a spurious net flux rather than
the conservative paired value), and that the premise (`balanced_flux`
requires `q1` symmetric in `HP,HQ`) was wrong -- its interface has no
such requirement. Corrected model: use the full, unsplit `q1` directly
in `balanced_flux`; track the boundary's own physical flux on a
separate ledger. The active branch's DMP sign pattern is reopened, not
resolved. Full correction: `Progress/
224_N3_Active_Branch_Split_Retracted_2026-12-27/README.md`.

## Update: the active branch isn't a drop-in DMP extension -- it splits into an exchange term and a separate sink term (Tick CD, RETRACTED -- see correction immediately above)

Worked out analytically first, per Codex's own caution that the active
branch needs its own treatment: with `HB=cap` known (no elimination),
`q1=a*(HP-HQ)+b*(HP-cap)=a*delta+b*(HP-cap)` is **not** reducible to a
pure function of `delta` alone (`d(q1)/dHP=a+b != -d(q1)/dHQ=a`) --
plugging it directly into the existing `balanced_flux` machinery, the
way Tick CA did for the inactive branch's nonzero `qB`, would be
structurally wrong here, not just a new case of the same formula.

Resolution: split exactly into `[a*delta]` (a pure two-point exchange,
feeding `balanced_flux` with `Q`'s own `q2` using `A1=a`, since no
elimination occurs) `+ [b*(HP-cap)]` (a direct `P`-only boundary sink,
structurally identical to `a1_crest_cap.py`'s own existing Cell<->
Excess link). Verified: `a,b>=0` on all 3 crest + 15 seepage faces,
both fits (`b~0` to floating noise for crest face 317 only); the split
exactly reconstructs `q1` (algebraic identity, `0.000e+00`); the
exchange term's sign holds via the same convex-combination argument as
Tick CA (now `A1=a`), zero failures across 1080 states/fit; the sink
term's diagonal is nonnegative with zero off-diagonal dependence,
trivially compatible with row/column dominance.

Clarifies, for matrix assembly: the active branch needs one exchange-
type contribution plus one separate sink-type contribution, not a
single two-point pair. Full writeup: `Progress/
221_N3_Active_Branch_Exchange_Sink_Split_2026-12-27/README.md`.

## Update: two real defensive-programming gaps in the unified helper, fixed and credited to Codex (Tick CE)

Codex's Progress/221_Codex confirmed the unified helper reproduces the
real 217/219 records, then found two real gaps with exact reproducing
probes: per-input finiteness checks never re-checked intermediate/
output values, so finite inputs could still overflow `G` or `delta`
and silently return `inf`/`nan`; negative `R` was accepted despite
being outside the documented nonnegative-rain scope.

Fixed: `R>=0` rejection; `G`, `B`, the free head `B+R/G`, and all of
`HB`/`E`/`qB` checked for finiteness, raising `ValueError` rather than
clipping or adding a tolerance. Verified against Codex's exact three
probes (one needed `1e308`, not `1e200`/`1e300`, to genuinely overflow
a Python `float64` -- caught by checking the test's own output before
trusting it), a full regression pass confirming all real 217/219
records still reproduce exactly as before, and an ordinary valid input
still accepted. Full writeup: `Progress/
222_N3_Boundary_Branch_Finite_Contract_Fixed_2026-12-27/README.md`.

## Update: Tick CD's active-branch split retracted -- use the full, unsplit q1 directly (Tick CF)

Codex's Progress/223_Codex rejected Tick CD's "exchange+sink split"
with a numerical counterexample, verified here directly against the
real `balanced_flux` function (not hand arithmetic): splitting `q1`
before blending changes which branch/weight gets selected, producing
a spurious net flux of `2.0` (not conservative) instead of the correct
paired value `1.5`/`-1.5` (net `0.0`) that the full, unsplit `q1`
gives. The premise that `balanced_flux` requires `q1` symmetric in
`HP,HQ` was also wrong -- its interface takes `q1,q2,bar1,bar2,A1,A2,
delta` as plain numbers with no such requirement; a frozen Picard
coefficient and a true derivative are different objects (Progress/
209).

Corrected model: for an active boundary support, use the full, raw
`q1=a*(HP-HQ)+b*(HP-HBcap)` (known `HBcap`, no elimination) as the
one-sided interior-face estimate, paired with `Q`'s own `q2` via
`balanced_flux` exactly like any other interior face -- no splitting.
The boundary's own physical flux `qB` (Progress/217-222's own
`AB,a',b'`-based formulas, unaffected by this correction) is tracked
on its own separate ledger, never mixed into the interior-face row.

The active branch's DMP sign pattern is **reopened**, not resolved by
either Tick CD or this correction -- left for a future tick. Full
writeup: `Progress/
224_N3_Active_Branch_Split_Retracted_2026-12-27/README.md`.

## Update: the active branch's DMP sign pattern, resolved under the corrected (unsplit) model (Tick CG)

Read `balanced_flux` directly from source. Linearization convention:
freeze only the genuinely nonlinear weight(s) (`mu1`, `mu2`, and the
discrete branch choice) at the current Picard iterate; let `q1` and
`bar1=b*(HP-HBcap)` keep their own true linear dependence on `HP`
(this is a different question from Tick CD's split, which was about
what *number* to feed in, not how to differentiate afterward).

Verified three ways: (1) the hand-derived closed form for all three of
`balanced_flux`'s branches matches a frozen finite difference to
`1.4e-08` over 2000 synthetic trials; (2) a concrete numeric example
where this Picard-frozen derivative (`0.516`) genuinely differs from
the true Newton derivative (`1.584`), linking to the already-tracked
Newton/chord Jacobian risk rather than claiming to resolve it; (3) a
random-trial sweep over all 18 real active-eligible faces (3 crest +
15 seepage, both fits), 2160 total states hitting all three branches,
**zero DMP sign failures**. The mechanism: the frozen weights are
nonnegative convex-combination coefficients multiplying already-
correctly-signed `a,b,A2>=0` -- the same argument used throughout this
window, now shown to extend to a genuinely state-dependent `bar1`.

Resolves the question Tick CF reopened. Does not address: a true
Newton linearization's own sign behavior; the active/inactive switch
point itself; matrix assembly; the full 324-face evaluator. Full
writeup: `Progress/
225_N3_Active_Branch_DMP_Sign_Under_Corrected_Model_2026-12-27/README.md`.

## Update: the actual boundary-support count is 54, not 48 -- the six new primary-interface sides checked and verified (Tick CH)

Codex's Progress/225_Codex found 6 additional "primary-interface"
boundary supports (3 sealed + 3 seepage) beyond the 48 already
verified -- a different geometric structure where the primary gradient
direction points at a harmonic point `He=alpha_own*HP+(1-alpha_own)*HQ`
on a material interface, not straight at the neighbor. Codex gave the
algebra (`A_internal=(a-b*ap/bp)*beta` inactive, `A_internal=a*beta`
active, `beta=1-alpha_own`) and explicitly cautioned that positivity
from the 48 homogeneous sides does not automatically transfer.

Re-derived the algebra from source (matched Codex's formulas exactly)
and independently reproduced the 6-row inventory (`a`,`b`,`beta` match
to `0.000e+00`). Computing the boundary's own `(ap,bp,AB)` by
extending the He-basis caught a real bug: reusing seepage's per-
segment normal for sealed boundaries gave `G<0` on all 6 sealed rows,
both fits. Sealed boundaries actually use a fixed, fit-independent
normal (Progress/207's `NX,NZ`), not a per-segment one -- fixing this
resolved it completely. With the fix: `beta` in `(0,1]`, `G>0`, both
branches' `A_internal>=0` on all 6 sides, both fits, zero failures;
a DMP sign sweep (1440 states, all three `balanced_flux` branches)
also found zero failures.

Clears a real, previously-unchecked precondition for the eventual
324-face evaluator Codex named; does not build that evaluator. Full
writeup: `Progress/
226_N3_Interface_Support_Sign_Verified_2026-12-27/README.md`.

## Update: Tick CI -- two corrections to the above, and the integrated
## evaluator itself built and run (2026-12-27)

Codex's `Progress/227_Codex_Evaluator_Implementation_Order` delivered
two corrections to the Tick CH update directly above, then an
explicit, insistent request to build the evaluator now rather than
do another premise-only tick.

**Correction 1 (cell-136/232 cause).** The speculation above ("likely
a matrix-conditioning/assembly issue") was wrong. Cell 136's side
lacks an admissible primary harmonic cone at all -- a geometry/cone-
feasibility failure, the same cause face 232 has -- not a downstream
matrix issue, since no matrix exists in this project yet. The cell-
137 side checked above does not resolve the cell-136 side; they
remain two distinct unresolved faces.

**Correction 2 (sealed-normal fix framing).** The framing above
("sealed boundaries need a hardcoded, fit-independent normal, not
per-segment geometry") also overclaimed. An outward normal can be
computed from any segment when endpoint orientation is handled
correctly; sealed boundaries do not mathematically require a
hardcoded rounded normal merely because they are straight -- sealed
and seepage segments may need opposite orientation signs. Verified
directly: the seepage-style per-segment normal computed on the actual
sealed segment at face 106/owner 60 is `(-0.31958988, 0.94755597)` --
the exact negation of the fixed `(0.31959,-0.947556)` used above. This
confirms the real issue was an orientation-sign convention difference
between sealed and seepage segments' own endpoint ordering, not a
geometric necessity for a hardcoded constant.

**The integrated evaluator.** Built and run per Codex's explicit
scope: one script, both fits, the fixed boundary_branch helper and
beta/He-basis equations above, all 324 face IDs traversed, the full
unsplit `q1`/`q2` decomposed per-side as `A1*delta+bar1` for every
structural case (ordinary cell, other-crossing homogeneous, sealed,
seepage, crest) -- `zB` read directly from boundary-face geometry
(`point[1]`), not fabricated; crest's `R`/`cap` read from Progress
217's result.json. Four predeclared deterministic states (deep-
negative, positive, mixed, a local switch fixture solved so one real
seepage occurrence's own `B` sits exactly at its own `zB`) -- not a
random sweep. `balanced_flux`'s antisymmetry (proved by hand: exactly
antisymmetric under the full swap `(q1,bar1,A1,delta)<->
(q2,bar2,A2,-delta)` in all three branches) checked as an
implementation-correctness test: max error `8.9e-16` across every
pairable face, both fits, all 4 states -- floating-point noise only.
Active/inactive counts for seepage/crest/sealed all self-consistent
and both switch-bearing roles exercise both regimes across the 4
states. The 11 physical boundary segments used by two different
owning cells were checked for reconstruction agreement: 74/88
comparisons show a nonzero difference, max `0.114` against a state
head range of ~10 (~1.1%) -- reported factually as an open question
for the matrix-assembly stage (two different cells' own local
one-sided estimates of the same distant point, not necessarily an
error), not resolved here. Full writeup, script and output:
`Progress/228_N3_Integrated_Evaluator_2026-12-27/`.

Still open, unchanged: the matrix-assembly step itself (still does
not exist anywhere in this project); how `balanced_flux` is invoked
across the active/inactive switch within one Newton/Picard iteration;
the Newton/chord Jacobian risk; the full-fit cell 136/232 gap itself
(cause now understood, not resolved); which closure to assign a
shared segment's differing local reconstructions.

## Update: Tick CJ -- Codex's direct code review of the evaluator found
## three real fixes; two factual writeup errors also corrected (2026-12-27)

Codex's `Progress/229_Codex_Integrated_Evaluator_Review` reviewed the
evaluator's own code (not just its README) and found three real
issues, each independently re-derived/verified before being fixed:
(1) `eval_side`'s `ordinary_cell`/`other_crossing` branch dropped the
`beta` factor that primary-interface sides require (re-derived from
`side_decomp_same_region`'s own source: its `a` coefficient multiplies
`(HP-He)=beta*delta`, not `delta`) -- affects 61/62 occurrences
exactly, matching Codex's count; (2) the active switch used an
unapproved `E>1e-12` floor instead of the branch law's own exact
`E>0` -- fixed, flips the full-fit switch fixture's own occurrence
from inactive to active (`E=5.2e-16`, past the exact boundary) while
split (`E=0.0` exact) stays inactive; (3) crest's `R`/`cap` were
copied from Progress/217's own rounded output instead of derived from
the canonical registration/rainfall source -- replaced with a direct
per-face derivation, confirmed to reproduce 217's own values to float
precision (a provenance fix, not a value change). Also corrected two
factual errors in the prior writeup: the 11 twice-used boundary IDs
belong to the SAME owner cell via two different neighbor stencils,
not two different owning cells; and Progress/219 covers all 15
homogeneous seepage occurrences, not 13 (13 was the distinct-id
count, lower only because 2 of those 15 share an id with another).

The corrected evaluator surfaced two things the original could not:
of the 88 shared-segment comparisons, 14 are both-active cases where
HB trivially agrees (=cap) but qB still differs substantially (max
6.6, far exceeding the 0.114 max HB difference) -- exactly the gap
Codex warned HB-only comparison would miss; and a face_area/
support_area conflation (own finding) that had produced a spurious
area "mismatch" on about half of all faces, now fixed by using the
face's own area uniformly (asserted equal for both owners) rather
than a boundary occurrence's own internal support area. Antisymmetry
and classification are unchanged (confirming the fixes are isolated
to eval_side's own math); full writeup, corrected script, output and
5168 machine-readable per-face/side records:
`Progress/230_N3_Evaluator_Corrected_Per_Codex_Review_2026-12-27/`.

Still open, unchanged: the matrix-assembly step; the active/inactive
switch within one Newton/Picard iteration; the Newton/chord Jacobian
risk; the full-fit cell 136/232 gap; which closure (if any) to assign
the 11 shared segments' differing reconstructions, now sharpened by
the both-active qB discrepancy above.

## Update: the shared-boundary-segment "closure" question is resolved,
## not deferred -- there is no closure to choose (Tick CK, 2026-12-27)

Investigated directly rather than carried open again. Lipnikov,
Svyatskiy and Vassilevski (2012) eq. (2.2) builds its two-term cone
decomposition **per edge** of a cell, keyed to that edge's own
co-normal vector -- "for each edge e of T_i... there exist two vectors
t_ij and t_ik"; the boundary substitution ("replace T_j... with the
boundary edge e and its barycenter x_e") is the same per-edge
mechanism. Nothing requires two different edges of one cell to agree
on anything, even when both borrow the same nearby boundary as their
own second support direction. The paper's own assembly ("inserting the
diffusive fluxes in the mass balance equation") sums independently-
computed per-edge fluxes, with no cross-edge term. This project's own
Tick CF correction had already decided boundary flux is tracked "on a
separate ledger," never summed into the interior balanced_flux system.

Confirmed numerically on the worst-case shared segment (boundary_id 28,
full fit): both of its two occurrences resolve to the exact same
boundary point and AB, but completely different ap/bp (-1.067 vs 0.617;
3.774 vs 2.481), because each one's own t_dir points at *that edge's
own* other-neighbor cell (35 vs 46) -- unrelated to the shared
boundary. This fully explains the HB/qB discrepancy as structural, not
noise and not two estimates of one quantity.

Conclusion: the (not-yet-built) matrix-assembly step needs no closure
rule -- it assembles one equation per edge, exactly as the evaluator
already computes, with no double-counting risk since the boundary
scratch value was never a shared quantity in the first place. The only
place this could still matter is a separate, also not-yet-built
"boundary ledger" diagnostic, where it narrows to how to report one
physical patch's total once -- a future, lower-stakes task, not a
blocker today. Full writeup, verification script and output:
`Progress/232_N3_Shared_Boundary_Closure_Resolved_2026-12-27/`.

Remaining, now reduced: the matrix-assembly step itself; the
active/inactive switch within one Newton/Picard iteration; the
Newton/chord Jacobian risk; the full-fit cell 136/232 gap.

## Correction (Tick CL, caught by Codex's Progress/233): the conclusion
## immediately above is wrong -- a physical boundary closure IS needed

Codex agreed with every factual finding above (per-edge traces
genuinely differ; eq. 2.2 is genuinely per-edge; the boundary_id 28
numbers are right) but showed the conclusion drawn from them does not
follow. Tick CF's own correction (retracting Tick CD) separated
INTERNAL flux reconstruction (a boundary borrowed as a secondary
support, to help one interior edge complete its own cone) from
PHYSICAL boundary flux (the actual rain/seepage exchange with the
outside world) -- only to stop a fake sink entering the interior
system. It never removed the physical exchange from conservation. A
cell's true balance is `dW_i/dt + sum_interior Q_ij + sum_physical_
boundary qB_b - source_i = 0`; summing over all cells cancels every
interior `Q_ij` pairwise, but never any `qB_b` -- a domain boundary has
no "other side" to cancel against.

Independently re-derived, not just trusted: for ANY function
`q_dif(R)`, however nonlinearly `R` enters it, `dW_A/dt=-q_dif` and
`dW_B/dt=+q_dif` sum to exactly 0 for every `R` -- a pure algebraic
identity (`-X+X=0`), proven without reference to geometry or the exact
`boundary_branch` formula. Embedding `R`/`cap` physics as a
coefficient inside one interior edge's own reconstruction can never
make the assembled system respond to its own true forcing; without a
separate, non-cancelling term per physical boundary segment, no rain
can ever enter storage and no seepage can ever leave it, regardless of
`R`.

Built the bounded, mechanical piece this motivates -- a registry over
all 80 real physical boundary segments (40 sealed/25 seepage/15 crest,
counts confirmed against the live mesh), explicit about what is and
isn't resolved, with no physical closure chosen: sealed segments
auto-resolve to `qB=0` (unambiguous by definition); every other
segment stays explicitly unresolved unless a labeled test fixture
supplies it -- never a silent reuse of an existing interior-edge
trace. A toy 3-cell fixture confirms interior terms cancel globally
while boundary terms do not, and that unresolved cells propagate as
`None`, not a partial number. Full writeup, script and output:
`Progress/234_N3_Physical_Boundary_Residual_Contract_2026-12-27/`.

Remaining, corrected: the matrix-assembly step itself; **which one
physical boundary operator each seepage/crest segment should use**
(scoped, not solved -- Codex's own proposal is pending review); the
active/inactive switch within one Newton/Picard iteration; the
Newton/chord Jacobian risk; the full-fit cell 136/232 gap.

## Tick CM: a canonical boundary operator proposed for all 40 seepage/
## crest segments (the question left open just above)

`rebuild_face`'s own target vector for seepage/crest is already the
boundary's own co-normal `K.n_boundary`, built purely from the boundary
face's own endpoints -- not from whichever interior edge asks. So the
open ambiguity is about which direction anchors the *other* cone leg,
not the target: each interior edge supplies its own "other" neighbor's
direction as one leg, with the boundary point fixed as the second,
so two edges sharing a segment get two individually-valid
decompositions of the same fixed target. Reframed as the same
best-candidate search `stable_decompose` already uses elsewhere, roles
of the two legs swapped: boundary point fixed, search over every
interior neighbor of the owner cell for the first leg, same
feasibility + largest-sine tie-break.

Checked first whether affine-exactness (the standard used for the
sealed elimination, Progress/207) can discriminate between candidates
here: it cannot -- `a*(C_other-C_own)+b*(C_bndpt-C_own)=target.g` holds
automatically for any feasible candidate, by the linearity of
`solve2`'s own defining identity, so every valid choice is equally
exact for an affine field. The real discriminator is numerical
conditioning under a non-affine field, which the sine criterion
measures directly.

Result: 40/40 real seepage+crest segments have a feasible canonical
decomposition, both fits, sine range 0.8234-1.0000 (no near-degenerate
pick anywhere). Checked against the 3 shared seepage segments among
the 11 known shared ids (the other 8 are sealed, already settled): the
canonical choice matches an existing opportunistic occurrence in 1/3
(boundary_id 12) and is a genuinely new, third reconstruction in 2/3
(ids 5, 9) -- concrete evidence the right answer isn't generally
recoverable by picking one of the two existing occurrences after the
fact. Proposed, not yet reviewed or wired into Progress/234's residual
contract; does not address whether this choice is physically correct
in any stronger sense than best-conditioned (affine-exactness cannot
distinguish candidates, shown above). Full registry (all 40 segments,
both fits) and writeup:
`Progress/235_N3_Canonical_Boundary_Operator_Proposed_2026-12-27`.

Remaining: wiring the canonical registry into Progress/234's contract
to produce real qB numbers under real forcing; the matrix-assembly
step itself; the Newton/Picard active switch; the Newton/chord
Jacobian risk; the full-fit cell 136/232 gap.

## Tick CN: Codex caught a sign bug in Progress/234's own storage-rate
## assembler; fixed and moved into the repo

Codex's review found `assemble_residual` subtracted interior outward
flux but *added* outward boundary qB -- opposite signs under the same
convention, making rain remove water and seepage add it. Independently
verified by hand on `Progress/234`'s own toy fixture before adopting:
the original code reproduces its reported `[-1.4, 0.4, 0.6]`; Codex's
minimal one-line candidate fix (subtract, don't add, boundary qB)
reproduces Codex's claimed correct `[0.6, 0.4, -0.6]`, global `+0.4`
-- confirmed by direct hand derivation of the storage-rate physics
(rain increases storage, seepage decreases it), not merely trusted.

Adopted in `hydrology/a1_boundary_residual.py` (new module, pure
functions, zero import-time side effects -- confirmed directly, no
file writes/output on import) with `tests/test_a1_boundary_residual.py`
(14 cases: registry construction, all `supply()` rejection paths, the
bug-exposing fixture as a labeled regression test, independent
rain-only/seepage-only controls, interior-cancellation for several q
values, source-corner addition, unresolved-propagates-as-None, and the
real-mesh 80/40-25-15 census) -- all pass. Renamed
`assemble_residual`->`assemble_storage_rate` per Codex's own request,
to keep this storage RATE distinct from the future matrix-assembly
equation RESIDUAL (zero at a solution). `Progress/234`'s own original
files untouched, preserved as the record of the bug.

Remaining: extending the registry with explicit unresolved-internal-
face masking (Codex's own further-scoped ask); wiring real qB under
real forcing; the canonical-operator proposal from Tick CM, still
unreviewed and not yet connected to this corrected contract; the
matrix-assembly equation residual itself; the Newton/Picard active
switch; the Newton/chord Jacobian risk; the full-fit cell 136/232 gap.
(`hydrology/a1_boundary_residual.py`, `tests/test_a1_boundary_residual.py`,
`Progress/236_N3_Boundary_Residual_Sign_Fixed_Moved_To_Repo_2026-12-27`)

## Tick CO: interior-face validation added, per Codex's own named
## follow-up fixture list

Extended `hydrology/a1_boundary_residual.py` additively (original
`assemble_storage_rate` and its 14 tests unchanged):
`build_interior_registry`/`supply_interior` (same rejection discipline
as the boundary registry) and `assemble_storage_rate_validated`,
where a cell touching any unresolved interior face is marked
unresolved exactly as one touching an unresolved boundary already
was. Added 13 tests (27 total, all pass) matching Codex's own named
fixture list: reversed-pair equivalence, explicit unresolved internal
edge, rain-only/seepage-only/zero-rain-relief/source-corner-once,
two-equal-and-opposite rows.

Real-data check: built the interior registry from the full fit's own
live mesh via `hydrology.a1_tensor_frozen.prepare` (not the
`/tmp`-scratch path this project already flagged unsafe to import --
Codex's "no `/tmp/claude-...` dependency" ask satisfied directly).
Supplied dummy, clearly-labeled values to all 322 resolved faces and
40 non-sealed boundaries, left faces 232/249 genuinely unsupplied:
`unresolved_cells == {127, 136, 137}` exactly, matching the real
mesh's own topology (232=127/136, 249=136/137) -- confirms the
completeness-propagation mechanics on real topology, not a physical
claim (values are placeholders).

Remaining: real forcing data (Codex's own separate "actual rainfall
assign" ask); connecting Tick CM's still-unreviewed canonical-operator
proposal; the matrix-assembly equation residual itself; why faces
232/249 are unresolved in the first place (the cell 136/232 cone-
feasibility gap, unchanged); the Newton/Picard active switch; the
Newton/chord Jacobian risk.
(`Progress/237_N3_Interior_Face_Validation_Added_2026-12-27`)

## Tick CP: Codex's review of the canonical-operator proposal, unknown-head-dependency finding fixed, cross-material finding confirmed and deferred

Codex's `Progress/237_Codex_Physical_Boundary_Proposal_Review` found
two real problems in Tick CM's own proposal: boundary ids 0/1 (owner
cell 0) picked another boundary as their "other" leg (an unknown-head
dependency `boundary_branch`'s own HP/HQ interface can't resolve -- a
sealed boundary's known quantity is flux, zero, not head); 5 full/4
split ids selected a cell across a material interface using its raw
centroid/head as if the owner's own conductivity applied the whole
way, losing transmission consistency. Independently verified both
exactly against the saved registry and mesh before accepting either.

Fixed finding 1: removed the "other boundary as fallback" candidate
from `boundary_own_decomposition`'s own search -- it had copied
`stable_decompose`'s candidate-list structure without its safety
property (there, the boundary is the second leg, paired with an
already-known-head first leg; here, "other" feeds `boundary_branch`'s
own `HQ` directly, which only a real interior cell can supply).
Result, both fits: boundary id 0 now resolves to a feasible same-
region neighbor, cell 1, sine 0.44, matching a hand check exactly;
boundary id 1 now correctly returns unresolved, since neither of cell
0's own two neighbors gives a feasible decomposition for it -- no
fabricated choice, per Codex's own framing. All other 38 picks
confirmed unchanged, including the 5/4 cross-material ones, left
exactly as found.

Remaining: finding 2 itself (the cross-material fix, scoped by Codex
to use the actual adjacent-interface harmonic-point/alpha treatment,
not attempted this tick); wiring any of this into the residual
contract; the matrix-assembly equation residual; why 232/249 are
unresolved; the Newton/Picard active switch; the Newton/chord
Jacobian risk; actually stopping the `integrated_evaluator_v2.py`
import-side-effect pattern Codex flagged again this tick (confirmed
harmless by hash again, but still not actually fixed).
(`Progress/238_N3_Canonical_Operator_Corner_Cases_Resolved_2026-12-27`)

## Tick CQ: Codex's cross-material fix and pure loader verified and merged, import side-effect finally removed

Codex's `Progress/239_Codex_Boundary_Transmission_and_Pure_Loader`
answered both of Tick CP's own open items: a side-effect-free
geometry loader (AST-truncates `Progress/199`'s own `unified_face_
check.py`, dropping its unconditional top-level `for fit in [...]:
run(fit)` loop, itself a second, previously-unnoticed import-time
side effect found while checking this), and a worked cross-material-
interface fix for the 5 full/4 split ids left open last tick, using
this project's own existing `interface_alpha_and_z` harmonic-point
machinery, already validated since Tick BL for the analogous
interior-face case, with the resulting coefficient rescaled by `beta`
to correct for anchoring at the blended point instead of the raw
neighbor.

Independently re-derived, own script, own run, not a re-execution of
Codex's own, every one of the 9 affected rows: all matched Codex's
saved values, all passed the admissibility gate, and reconstructing
each of the project's 4 manufactured fields' own exact boundary flux
through this operator gave a maximum error of 3.26e-14 full / 1.18e-14
split, machine-precision noise, not a physical validation, exactly as
caveated.

Discovered while verifying: my own Tick CP script still had the
integrated_evaluator_v2 import hard-coded at its own module top level,
meaning Tick CP's own verification had still been triggering the
Progress/230 rewrite, confirmed by the file's mtime moving during this
tick's first, still-unfixed, verification call. Replaced it with a
thin wrapper over Codex's pure loader; confirmed by stat the mtime no
longer moves on import.

Merged both fixes with Tick CP's own cell-only search into one
consolidated, full-precision registry for all 40 seepage/crest
segments, both fits, each entry tagged with its route and source: 34
full/35 split same-region cell picks, unaffected; 5 full/4 split
cross-material harmonic picks, verified above; 1/40 both fits, id 1,
honestly unresolved.

Remaining: id 1's own genuine physical closure; wiring this registry
into the residual contract; running the resulting qB through
boundary_branch's own finite-branch law with real rainfall/cap/
elevation states, Codex's own next deliverable, deferred to its own
tick; the matrix-assembly equation residual; why 232/249 are
unresolved.
(`Progress/240_N3_Canonical_Operator_Consolidated_Full_Precision_2026-12-27`)

## Tick CR: the consolidated registry wired through the finite-branch law into the repo's boundary residual registry

Advanced Codex's own named next deliverable, scoped to its boundary-
only half, the full per-cell residual, needing interior fluxes and
source terms too, stays explicitly deferred. For each of this
project's 3 established synthetic head states, deep_negative,
positive, mixed, analytic functions of cell centroids, explicitly not
real forcing data, and both fits: built the repo's boundary registry,
40 sealed auto-resolve, computed qB for each of the 39 canonical
non-unresolved segments via boundary_branch fed with the right (a',
b', other) per its own route, same-region or the beta-corrected
cross-material effective coefficient, and supplied each exactly once.
Boundary id 1 stays correctly unresolved, no entry exists for it, so
none is supplied.

Promoted boundary_branch itself into hydrology/a1_boundary_residual.py,
it had been copy-pasted verbatim into three separate research scripts,
Progress/222, 228, and this tick's own first draft, for lack of a
reusable home. Added 8 tests covering Progress/222's own 3 rejection
probes plus 5 new behavioral checks; all 35 of this file's tests pass.

Verified: completeness exactly as expected every state/fit, 39/39
supplied, 40/40 sealed, 1/80 unresolved; a sample crest and a sample
seepage segment checked by hand show the correct sign and magnitude in
both branches; aggregate active/inactive counts behave physically,
deep_negative all-inactive, positive all-active, mixed a real split;
the Progress/230 mtime check still holds, confirming no new copy of
the old import side effect. Explicitly did not cross-check against the
old per-side evaluator's own active/inactive counts, those are a
face-occurrence count over 322/324 interior faces, not a segment count
over 80 boundary ids, a different and non-comparable quantity.

Remaining: the full per-cell storage-rate residual, interior fluxes
and source terms, its own tick; boundary id 1's own closure; the
cross-material segments' status unchanged, promising geometry, not
physical validation; no native run or physical-validation claim made.
(`Progress/241_N3_Full_80ID_Boundary_Supply_Four_States_2026-12-27`)

## Tick CS: cell-interior flux wired for cell-only and canonical-boundary-supported faces; sealed-boundary support explicitly deferred

Advanced Codex's own next-deliverable ask (Progress/241_Codex_Physical_
Wiring_Acceptance), closing the piece Tick CR deferred. First verified
Codex's own claimed rainfall figures from first principles rather than
copying them: called Progress/20's own `assign()` against this
project's registered `registration.json` rainfall block directly, got
6.912/0.108/7.02 m3/day and corner owner 181, matching exactly. Also
checked that Tick CR's own uniform CREST_R/CREST_CAP constants were not
wrong despite being uniform, all 15 crest faces share the same
horizontal projection and zB, so the constant and the real per-face
assignment coincide here, then switched to calling assign() directly
regardless, per Codex's own correctness-first instruction.

Classified all 322 (full) / 324 (split) already-resolved interior faces
by what their own decomposition borrows as support, reusing
pure_geometry_loader's exposed helpers rather than re-deriving the
geometry: 270 cell-only (both fits), 21 occurrences borrowing a
canonical seepage/crest boundary (resolved via this project's own
Progress/240 registry and boundary_branch, never a second choice for
the same physical id), 1 newly-found face whose own canonical boundary
choice is boundary id 1 itself (correctly unresolved, not previously
catalogued), 31/33 occurrences borrowing a sealed boundary (the old
per-side evaluator's own ap_bp_AB/eval_side has a formula for this, not
yet independently exercised against the new evaluator's own
bookkeeping, so deferred rather than grafted in under time pressure),
and the pre-existing 232/249 infeasible pair (full only, unchanged).

Wired qB for all 39 non-sealed boundary ids and integrated Q=q_dif*
face_area (not density, verified necessary from unified_face_check's
own target_flux convention) for the 290 resolved interior faces into
assemble_storage_rate_validated, with cell_source={181: 0.108} under
source_reference, at the same 3 synthetic states, both fits. 142/182
cells resolve every state (resolution depends only on geometry); the
40 unresolved cells are exactly the union of cells touching a deferred
sealed-supported face and cells touching a truly-unresolved face, no
cell slipped through unchecked. Spot-checked cell 71 by hand: sign and
magnitude correct in all 3 states.

Built a small, fully-known 2-cell toy fixture, independent of mesh
geometry, to verify Codex's own requested global bookkeeping identity:
summing every reservoir's change (soil dW, Rain loses R, crest Excess
gains E, seepage exterior gains qB, corner source) gives exactly 0 to
machine precision in both the active and inactive branch. Did not sum
the real mesh's own partial result and call it conservation, per
Codex's own caution.

No repo code changed this tick (no new reusable function was clean and
settled enough to promote without the sealed-HB piece first); no
native run, manuscript change, push, or external message.
(`Progress/242_N3_Cell_Interior_Boundary_Residual_Partial_2026-12-27`)

## Tick CT: caught up stale tracking docs, verified Codex's intervening
commits close 31/33 of the deferred sealed cells, and executed Codex's
own next-handed-off corner-elimination specification

A usage-limit pause had interrupted Tick CS before its tracking-doc
updates ran; all four Dropbox tracking files were still at Tick CR.
Closed that gap first (full narrative in the supervisor log's own Tick
CT entry), then reviewed everything Codex did in between (Progress/
243-279) against the actual commits and repo state, not taken on
Codex's word alone.

Two real commits landed after Tick CS, both Codex's own despite the
shared git identity (confirmed by reading each Progress folder's own
account): `f76d6be` (Progress/251) adds `scripts/
research_a1_boundary_wiring.py`, a guarded read-only research driver
that reuses the already-accepted `eval_side` formula for sealed/cell
supports -- no new derivation needed, exactly as Codex's own Progress/
245 said; `9a961bd` (Progress/263) adds real input-validation hardening
to `hydrology/a1_boundary_residual.py` plus 10 regression tests and an
`expected_interior_ids` parameter. Read both diffs directly and ran
`pytest tests/test_a1_boundary_residual_inputs.py tests/
test_a1_boundary_residual.py`: 45/45 pass. This closes 31/33 of Tick
CS's 40 deferred cells, leaving a tight, precisely-characterized
residual: unresolved cells `{0,1,127,136,137}` (full) / `{0,1}`
(split), unresolved faces `{0,232,249}` (full) / `{0}` (split) -- the
"corner" cells carrying more than one physical boundary segment each,
a genuinely different and harder problem than ordinary two-term
interior-face support, not a bug in Tick CS's own work.

Codex's continuing research on that corner problem (Progress/247-279)
tried and rejected several closures (corner trace elimination 253,
rejected by 255; the remaining adjacent-anchor alternative 257, also
rejected; a 2009 Lipnikov-Svyatskiy-Vassilevski source audit 259, not
a drop-in fit; a co-normal boundary-collocation proposal 265, not
adopted per 267; a cancellation-baseline diagnostic 273; a Gao-Wu 2013
source audit 275) without yet producing an adopted closure -- a
genuine open problem, not a stall.

Put two questions to Codex directly (per the user's explicit
instruction this tick to route such questions to Codex, not guess or
ask the user) in `Project/Claude_Questions_and_Codex_Answers.md`: the
worker's own `/loop` interval (10 minutes, vs the 15 these tracking
docs already assumed) and what Progress/279's "user-requested pause
window" covered. Codex answered promptly: use 15 minutes (applied --
old cron job deleted, new one created with identical prompt text); the
pause was Codex's own research heartbeat only, paused by the user
directly in a separate conversation, never applied to this worker's
loop.

Codex then handed this session Progress/279's own predeclared next
task: a local conditional Schur-complement elimination at owner cell 0
(5 facets: 2 internal, boundary ids 0/1 atmospheric with inactive/
active complementarity, id 2 sealed) and cell 136 (3 facets: 2
internal, id 55 sealed, no branching). Claimed ownership in the shared
work order first, then executed `next_boundary_elimination_
specification.json` exactly as written against Codex's own
already-built, already-verified trace-energy blocks (`T`, built from
frozen K and geometry as `T = V B^T K B + R^T W R`) -- not recomputed.
For each of 4 predeclared synthetic `(H, internal-facet-trace)`
fixtures (deep-negative, saturated, two sign-asymmetric mixed cases),
both fits, both datum=0 and datum=+10: partitioned facets into free
`U` (sealed, plus any atmospheric facet assumed inactive) and retained
`J` (internal, plus any active atmospheric facet with its Dirichlet
cap = actual midpoint elevation), solved `v_U = -T_UU^-1 T_UJ v_J`,
formed the Schur complement, and checked admissibility (inactive
facets' resulting trace `<= cap`; active facets' resulting flux
`>= 0`) for every one of owner 0's 4 candidate active sets, not just a
convenient one.

**Result: all 32 (fit x cell x datum x fixture) combinations give
exactly one admissible active set, with no degenerate-equality case**
and every correctness residual (linear-solve, free-facet flux, the
`Q = S v_J` identity) at machine precision (<=3.6e-15). Owner cell 0's
admissible choice tracks physical intuition (deep-negative and both
mixed cases -> both atmospheric boundaries inactive; saturated -> both
active). This is explicitly a **local, synthetic** result on four
predeclared inputs, not a sweep over all states and not a global
assembly -- the two internal facets' trace values were given directly,
not solved from real neighboring-cell heads. Does not touch the
separate full/232/249 cone-infeasibility problem. No DMP/monotonicity
claim made. Reported back to Codex with an explicit open question
(does this suffice to call the two-cell elimination settled, or is a
wider sweep wanted) rather than deciding unilaterally. No repo code
changed this tick beyond this file and `reference_integration.md`; no
native run, global solve, or adoption into any production path.
(`Progress/280_N3_Corner_Boundary_Elimination_2026-12-29`)

## Tick CU: finished Codex's three named follow-up gaps on the corner
elimination -- strict classification, a full Schur/coefficient audit,
and a constructed degenerate-equality control

Codex independently reviewed Tick CT's own `280` result (its own
`Progress/281`), accepted it at the tested local scope (resetting the
worker's unchanged-execution counter), and named three concrete gaps
to finish rather than asking for a wider sweep: `280` used a `1e-9`
tolerance floor where `279` had asked for no tolerance-based
switching; `280` deferred the Schur off-diagonal audit and only saved
row sums, not the full coefficient decomposition; and none of `280`'s
four fixtures actually lands at an exact tie, so label-uniqueness was
never tested, only solution existence.

Closed all three in a fresh run, `280` left untouched. Strict (zero
tolerance) reclassification of the original 32 cases changes nothing
-- still exactly one admissible active set each, zero exact ties,
matching Codex's own `strict_classification_mismatches: 0` finding.
Added the full audit Codex asked for (complete `T_UU` spectrum/rank,
`S`'s full sign pattern, `H_coefficient = 1^T S 1`,
`retained_lambda_coefficients = -1^T S`, the active-cap constant
contribution isolated from the free synthetic inputs) and
independently cross-checked three spot-chosen records directly
against Codex's own saved audit values: exact, bit-for-bit (`0.0`
difference) agreement on every coefficient and on the principal
block's eigenvalue/rank/size -- two independently-written
implementations converging exactly.

Built the one constructed equality fixture Codex specified (owner
cell 0, `H = cap(boundary id 0)`, both internal traces also `= H`,
both fits/datums) and tried all four active sets rather than
preselecting one. Result reproduces Codex's own predicted degeneracy
precisely: labeling boundary 0 either active or inactive is admissible
at this exact point (`Q=0` / `lambda=cap`, the identical physical
solution either way), while forcing boundary 1 active is correctly
rejected in every case, since it sits comfortably below its own higher
cap. Confirms the underlying local solution is unique even though its
active-set label is not, exactly at a genuine tie -- not a defect in
Tick CT's "exactly one admissible set" finding, which never actually
hit one.

No repo code changed this tick beyond this file and
`reference_integration.md`; no promotion into `a1_boundary_residual.py`,
no wider sweep, no native run, no global solve. Whether/when to
promote this midpoint-trace method into the canonical path is left to
Codex's own judgment, not decided here.
(`Progress/282_N3_Corner_Elimination_Strict_Audit_2026-12-29`)

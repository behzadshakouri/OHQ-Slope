# A1 spatial-method candidate: nonlinear monotone flux, proposed not yet verified

This is the "separate bounded design and verification" that
[a1_spatial_options.md](a1_spatial_options.md) said the sign-gate failure
required, and that no later tick had yet written. It is a candidate and a
verification plan only: no native code, JSON, engine, or pin is touched here,
and no mesh/fit/tolerance decision already on record is reopened.

## Why both tried linear methods failed the same way

Two independent linear candidates have each been built and have each failed
the same discrete maximum-principle (sign) screen on this project's actual
registered, skewed meshes:

- The corrected two-point flux (N3c/N3d1/N3d2, [a1_operator.md](a1_operator.md)):
  fails the sign gate on all twelve mesh/fit combinations; the uncorrected
  finest/full case additionally carries a spurious positive eigenvalue.
- The source-reproduction P1-style element candidate ([a1_elements.md](a1_elements.md)):
  "energy-positive but nonmonotone" on the same geometry.

[a1_spatial_options.md](a1_spatial_options.md) already derives why a *scalar*
two-point replacement cannot fix this: matching the exact-field flux for an
arbitrary affine field `H=a*x+b*r+c` requires the vector identity
`T*(delta_x,delta_r) = area*Ks_base*(Ka*M*n_x,n_z)` for a single scalar
conductance `T`, which a skewed face (nonzero `delta_x` on a near-horizontal
face, or nonzero `delta_r` on a near-vertical one) cannot satisfy. This is a
structural property of two-point schemes on non-K-orthogonal grids, not a
tuning error — consistent with both the corrected-FV and the P1 element
attempts failing the same way for the same underlying reason.

This is also the shared root cause behind N2's own open "skew/gradient and
nonlinear wetting-front" item ([reference_integration.md](plans/reference_integration.md)'s
N2e closure): a spatial operator without a maximum principle is exactly the
kind of operator that produces spurious over/undershoot at a sharp unsaturated
wetting front, independent of time-step choice. Resolving the spatial gate
below is a prerequisite for N2's remaining item, not a full resolution of
it — N2 would still separately need temporal/nonlinear front treatment once
the spatial operator itself is sound.

## Why a single additional linear scheme is unlikely to close the gate alone

A *linear* multipoint scheme (interpolating each face's flux from more than
two cells, e.g. an MPFA-style construction) can satisfy the full vector
identity above, since it has enough free stencil weights to match both
components of the required flux instead of only one scalar. That resolves
consistency on a skewed grid. It does not by itself restore a maximum
principle: it is well established in the finite-volume literature that linear
multipoint schemes can still produce off-diagonal entries of the wrong sign
once the mesh is skewed enough or the conductivity anisotropy/layer contrast
is large enough — precisely this project's situation (~56-74 degree face
nonorthogonality from N3a/N3b, plus a real layer conductivity contrast). A
linear fix for consistency is not a substitute for the sign-gate test this
project already uses; it would need to be checked, not assumed.

## Candidate: a nonlinear, monotonicity-enforcing flux

The applied-math literature's established answer to exactly this combination
(skewed grid + anisotropy/layering + a required maximum principle) is a
*nonlinear* two-point/multipoint flux: each face flux is still built so that it
is consistent in the sense above, but is assembled as a convex combination of
two (or more) one-sided candidate stencils, with the combination weights
chosen, as part of evaluating the flux, so that every resulting off-diagonal
coefficient is nonpositive by construction (the governing references in this
family are commonly cited as Le Potier (2005) and the Lipnikov-Shashkov-
Svyatskiy-Vassilevski nonlinear-FV line of work; this document names the
method family, not a specific paper's exact formulas, since those would need
to be checked against the primary source before being treated as verified).
Because the weights depend on the current pressure field, the discrete
operator becomes nonlinear even though the underlying PDE (Darcy flow) is
linear in pressure for a fixed conductivity field.

This is the natural next candidate specifically because it targets the one
property neither tried linear method achieved (sign/maximum-principle), while
the consistency property both linear attempts already struggled with on this
geometry is also satisfied by construction. It is not assumed to work here
without the same kind of independent check this project has run on every
other candidate.

### Honest new costs this would introduce, not already present in the linear candidates

- **Genuine nonlinearity.** Even for this constant-in-time conductivity
  problem, the flux law becomes solution-dependent. The existing native
  Newton/Jacobian machinery (already built through N3g/N3d2) would need the
  flux's own derivative with respect to the local pressures it depends on,
  not just the fixed linear stencil weights used today.
- **Stencil bookkeeping.** Each face now draws on more neighbor cells than
  the current two-point link structure declares; the native JSON's per-link
  declaration and the `GetAvgOverLinks` third-node pattern already used for
  the source-element candidate ([a1_elements.md](a1_elements.md)) would need
  to be re-examined for whether it can carry the extra stencil points this
  needs, or whether a different native representation is required.
- **A fallback/degenerate case.** Where a face's two candidate one-sided
  stencils agree in sign already (most of the interior, probably), the
  nonlinear correction should reduce to something close to the existing
  corrected flux; only the genuinely skewed/anisotropic faces should need the
  full nonlinear treatment. This should be checked, not assumed, since an
  implementation that silently applies the nonlinear path everywhere would be
  harder to audit against the existing exact-field evidence.

None of this is claimed to be solved by writing this document. It is exactly
the kind of complexity a1_spatial_options.md's closing line ("the next spatial
plan must state the numerical method or mesh change... and recheck spectrum
and extrema before any long native case") asked to be stated up front, not
discovered mid-implementation.

## Predeclared bounded first step (not yet started)

Before any native JSON or engine change, and before touching the existing
twelve-case mesh/fit matrix: a **standalone, native-independent Python
prototype** of the candidate flux on the two simplest already-existing
manufactured cases from N3c/N3d1 (the original finest grid, both fits),
reusing their already-saved exact affine test fields and material data,
with these acceptance criteria predeclared now rather than chosen after
seeing a result:

1. **Exact-field consistency**: reproduces the same affine-field flux exactly
   (to the same tolerance already used in N3c, order 1e-13 m³/day) that the
   corrected two-point flux already passes — the new method must not regress
   a check the old one already met.
2. **Sign/maximum-principle**: every assembled off-diagonal operator entry is
   nonpositive on both the original and the agglomerated finest/full grid —
   the specific check both prior candidates failed.
3. **Conservation**: the assembled operator's row sums reproduce the same
   near-machine-precision conservation already demonstrated for the linear
   corrected flux (order 1e-14 to 1e-16, matching N3c/N3d1's own figures).
4. **Spectrum**: no positive eigenvalue on the original finest/full case,
   matching the screen already used in N3d1/N3d2.

A prototype that fails any of these is a genuine, reportable negative result,
preserved the same way every other failed attempt in this project has been
preserved — not grounds to relax the criterion. A prototype that passes all
four is still only a manufactured-field, two-grid, offline result: it would
not yet license a native JSON implementation, a full twelve-case sweep, a
transient run, or any claim about N2's wetting-front behavior, each of which
would need its own separately predeclared bounded step after review.

No file referenced above was modified to write this proposal. No native
execution, repo code change beyond this document, or scientific
threshold/tolerance was touched.

## Result of the predeclared first step (2026-12-26/27; see the dating
correction note in `reference_integration.md`'s Tick AY entry)

The simplest member of this family — an all-or-nothing per-face suppression
of the tangential correction wherever keeping it would violate the sign
criterion — was implemented and run exactly as predeclared, on the real
registered original finest grid (182 cells), both fits. Full evidence:
Dropbox `Progress/184_N3_Nonlinear_Flux_Prototype_2026-12-27/`.

Result: **3 of 4 criteria pass, 1 fails.** Sign/maximum-principle, spectrum,
and conservation all pass (0 negative off-diagonal entries on either fit,
versus 181/177 for the existing scheme; no positive eigenvalue, versus a
confirmed-matching 4.81032e6/day on the `full` fit). Exact-field consistency
fails (0.587 / 0.363 m³/day against the 1e-8 target) — an improvement over
fully suppressing every face (the already-documented 1.991 m³/day case above)
but not adequate on its own. 158 of 324 faces needed suppression on both
fits.

This is a genuine partial result, preserved and reported as such rather than
adjusted. It shows monotonicity and a correct spectrum are jointly achievable
without breaking conservation, and that the binary suppress/keep choice is too
coarse to also hold consistency. The natural next bounded step — not yet
started — is a graduated version: scale each face's correction by the
largest factor in [0,1] that keeps every entry it touches sign-safe, instead
of dropping it to exactly 0, reusing the same four criteria.

## Result of the graduated-weighting second step (2026-12-26; Tick AZ) —
predicted improvement not observed

The graduated version above was implemented and run against the same real
registered grid, both fits. It converges cleanly (2–3 rounds, after fixing
two numerical cycling issues preserved in the script's own comments) and
passes the same three criteria as the binary prototype (sign, spectrum,
conservation). **The predicted consistency improvement did not materialize**:
the worst-case exact-field error is bit-identical to the binary prototype's
own figure on both fits (the single worst-offending face genuinely needs
full suppression, λ=0, under either construction), and the RMS error across
all 324 faces × 4 manufactured fields differs from the binary result only
from the 8th significant figure — not a meaningful difference. Of the 118
faces needing any reduction, 53 landed at a nominally intermediate λ, but
every one of those 53 rounds to 0.0000 at four decimal places: on this mesh,
clearing a violation apparently requires giving up nearly all of a touched
face's correction, not a modest fraction of it. Full evidence: Dropbox
`Progress/185_N3_Graduated_Flux_Prototype_2026-12-26/README.md`.

This narrows the open question rather than confirming the earlier
prediction: a *local* reweighting of the existing linear correction term —
binary or continuously graduated — caps out at essentially the same
consistency cost on this mesh. The literature's actual nonlinear MPFA/
Le-Potier construction (named as the target family from this document's
first version) does not work by reweighting this shared correction term at
all; it builds the flux from one-sided conormal decompositions instead. That
larger, not-yet-attempted implementation is now the better-motivated next
candidate, rather than a further local variant of the reweighting idea
tried in this and the prior step.

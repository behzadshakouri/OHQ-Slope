# A1 applied-operator preflight

The frozen JSON expressions pass N3c, but applying those fluxes to physical
storage introduces a separate spatial gate. `validation.a1_operator` assembles
an independent saturated, closed-boundary semidiscrete operator on the registered
original and agglomerated A1 meshes, for both fits. No native evolution is run.

For unit width, each capacity is `C_i = area_i * specific_storage_i`. Independent
weighted least-squares solves in `(x,r)` produce linear gradient stencils;
physical half-distance series resistance and tangent correction produce each
face row `Q_f = B_f H`. Signed face assembly then gives `dH/dt = A H` with
`C A = -div(B)`. No artificial unit storage replaces the A1 capacity.

The audit checks constant-head preservation, capacity-weighted conservation,
four exact layer-compatible face fields, the eigenvalue spectrum, and the signs
of off-diagonal coefficients. Full matrix/eigenmode/witness records are retained.
NumPy is required only for this offline diagnostic, not the app or flow engine.

```sh
OPENBLAS_NUM_THREADS=1 python3 -m validation.a1_operator \
  --registration /path/to/registration.json \
  --derivative /path/to/mesh_derivative.json \
  --output /path/to/new/operator-audit
```

The CLI separates `implementation_identities_passed` from
`promotion_gate_passed`; a successful command does not imply promotion.
`ready_for_native_forward` stays false regardless of bookkeeping results.

## Actual findings — 20 December 2026

All twelve operators preserve constants and weighted water balance to relative
2.22e-16 and 1.35e-16; face-field error is at most 3.85e-14 m³/day. Five focused
tests verify an exact orthogonal matrix, capacity scaling, layer series
resistance, invalid capacity rejection, and a conservative skew counterexample.

All twelve fail the off-diagonal sign gate, with 59–181 significant negative
coefficients and 127–415 couplings outside endpoint adjacency. Each record gives
a constructive witness: from a 10 m constant head plus a positive 0.001 m donor
pulse, an initially minimal receiver has a negative time derivative. This
refutes monotonicity without a transient solve. It is not water-balance failure.

The original finest full-fit mesh also has a positive eigenvalue of
**4.81032e6/day** (e-folding time approximately **0.018 s**). The other eleven
pass the predeclared nonpositive-spectrum screen; their near-zero positive
values are roundoff relative to the operator norm. Conservatively merging
slivers removes that observed positive eigenvalue but does not repair
monotonicity. Spectral decay alone does not establish a maximum principle,
nonlinear stability or transient accuracy.

A supplemental bounded eigensolve review saved dominant eigenvectors and their
residuals, retaining the initial operator records. This is independent matrix
analysis, not yet native Full-Jacobian confirmation. Neither a smaller time step
nor a more complete Jacobian repairs a positive semidiscrete eigenvalue.

## Required next work

Confirm the applied operator against the isolated candidate's native complete
water Jacobian using the real A1 Soil storage law, without changing the production
pin. The existing archived-polygon replay guard does not cover these templates;
an explicit new research profile and provenance are required. Check the unstable
finest/full mode and an agglomerated control before any long history run.
Then investigate a consistent spatial correction or admissible mesh treatment
under a separately saved plan, retaining the failed sign/spectrum evidence.
Do not disable correction, change conductivity or relax criteria silently.
Pressure sampling and rainfall/ponding/seepage controls can proceed independently;
actual-case histories, physical validation and FS UQ remain gated.

Detailed evidence: Dropbox
`Progress/16_A1_Applied_Operator_Audit_2026-12-20`.

The [N3d2 native Full derivative check](a1_water_jacobian.md) now confirms
the original finest/full positive eigenvalue across three perturbation scales
and the agglomerated control's nonpositive spectrum. The spatial sign gate
remains open; this was not a transient run or a method repair.

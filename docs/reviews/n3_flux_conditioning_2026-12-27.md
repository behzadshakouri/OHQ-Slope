# N3 flux review: consistency failure and isolated support-selection candidate

The first nonlinear flux research prototype (`3a97e37`, BF191) does not
pass the existing `1e-8 m³/day` consistency screen even on its single-region
stencils. Its largest errors, approximately `4.08e-5` to `8.12e-4 m³/day`,
are traced to face 101, side 57→56, with first-valid support 58. The support
vectors have normalized determinant `1.763e-12`; coefficient sums reach
`3.73e12`. Recomputing the same selected stencils and fields at 80 decimal
digits reduces those errors below `2.15e-69`, supporting a cancellation
diagnosis. Explaining the error does not waive the gate.

Existing same-region neighbour 70 offers a positive, well-conditioned cone
(normalized determinant `0.842`). An isolated research candidate ranks the
existing feasible supports by normalized determinant, preserving a
homogeneous stencil when available. It does not widen the mesh, fit tensors,
relax the scientific screen or modify production code.

The **original 242 face IDs** were frozen before the selection change. All
four fields on those faces, both material fits, and Python 3.10.12/3.12.16
pass the unchanged screen; the maximum is `1.954e-14 m³/day`. Original
prototype results are exactly reproduced under Python 3.10; runtime-dependent
double-arithmetic differences are retained separately. The candidate's new
278/46 homogeneous/crossing classification is reported alongside the original
242/82 counts, so reclassification cannot conceal the original hard faces.

This is limited candidate consistency evidence. Interface errors remain;
physical boundary laws, matrix signs/spectrum, nonlinear iteration and
transient properties remain unqualified. Ranking supports alone does not
prove conditioning on another mesh: report amplification and reject an
unacceptable representation rather than clipping residuals or relaxing gates.

Next: preserve BF191, review/adopt the attributed stable-selection candidate
in a new research folder, retain the fixed cohort and focused regression,
then address heterogeneous interfaces and the separate crest cap/ledger
contract before full assembly. No native build/run, physics/tolerance/pin
change or promotion is assigned.

Research evidence and executable diagnostics remain in Dropbox under
`Progress/192_Codex_Flux_Conditioning_Review_2026-12-27/`; no research data or
binary is vendored into this repository.

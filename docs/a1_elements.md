# Source-compatible element spatial assessment

This assesses a conservative P1 element route inside the OHQ-first plan; it does
not replace the current finite-volume method or close its failed spatial gates.
A stdlib geometry/operator implementation is compared with the guarded supplied
A1 solver's mesh and original geometry-assignment prefix, plus independent NumPy
stiffness assembly. The original transient/calibration solver is never called.

## Spatial equations and source conventions

For triangle area `Ae` and linear shape gradients `(b_i,c_i)`,

`M_i = sum_incident(Ae/3)`,

`S_ij = sum_e Ae*Ke*(Ka*b_i*b_j+c_i*c_j)`.

In the saturated assessment, `C_i=M_i*Ss` and `dH/dt=-C^-1*S*H`.
Symmetric positive tensors give nonnegative element energy because each element
contributes `Ae*Ke*[Ka*(sum b_i*H_i)^2+(sum c_i*H_i)^2]`. Pair exchanges with
`T_ij=-S_ij` conserve water, but individual/aggregated transmissibilities can be
negative. Energy stability therefore does not establish a maximum principle.

The mesh matches the source's terrain-following nodes and triangle ordering.
For the chosen `nx=8/16/24`, source integer truncation actually produces
7/15/23 horizontal intervals. The three `(nx,nz)` choices `(8,4)/(16,8)/(24,10)`
have **40/144/264 nodes**, keeping the 300-node assessment bound.

Material multipliers follow the source's **triangle-centroid** layer selection.
This is a numerical source convention, distinct from exact interface-fitted
physical material regions. Its area errors are reported rather than hidden.

## Run and findings

```sh
OPENBLAS_NUM_THREADS=1 python3 -m validation.a1_elements \
  --registration /path/to/registration.json \
  --reference-python /path/to/python-with-compatible-numpy-scipy \
  --output /path/to/new/element-assessment
```

NumPy is used only by offline audits; the supplied-source worker uses an explicit
compatible Python/SciPy runtime. Both implementations' matrices and provenance
are retained. Six grid/fit assessments pass geometry/source/algebra/energy gates:

- Coordinate difference ≤8.89e-16 m; lumped-volume difference ≤2.23e-16 m³.
- Source stiffness difference ≤5.69e-14; shape-gradient difference ≤7.82e-14.
- Relative symmetry/constant residual ≤6.06e-17/1.22e-16.
- Physical area error ≤3.56e-15 m²; affine-field energy error ≤1.18e-12 relative.
- All spectra pass the predeclared nonnegative-stiffness/nonpositive-head screen.

All six still fail monotonicity: **56/240/460 negative head off-diagonals** by
grid, for both fits. Constructive positive-pulse/negative-receiver-derivative
witnesses are saved. Unlike the diagnosed corrected-FV case, no positive energy
mode is found; this does not repair the extremum failure. The largest source
centroid-assignment material-area error is **1.7112 m²** on the coarsest grid;
finer errors are not monotone, so these three meshes are not convergence proof.

Four focused tests include exact anisotropic triangle stiffness, source grid
counts/total area, degeneracy/budget rejection and an energy-positive but
nonmonotone triangle. An initial stdlib linspace formula failed to force its
endpoint, generating duplicate shoulder coordinates a rounding unit apart.
The guard rejected the near-zero element; matching the source's exact endpoint
semantics fixes the geometry without regularization or tolerance changes. The
failed test log remains.

## Decision and native feasibility gate

Retain this as a source-reproduction candidate, not a validated spatial repair.
A separate bounded native JSON task can verify element pair exchanges and the
source's arithmetic mean of all three nodal conductivities. Endpoint-only
averaging cannot reproduce that nonlinear source law.

An inspected JSON construction uses a unique per-triangle endpoint-sum quantity
on its three edge links. At each vertex, two matching incident links give
`(2*incident_mean-self_conductivity)/3`, the triangle mean. The pinned
`Block::GetAvgOverLinks` counts only links with that quantity. This is a design
based on source inspection, **not yet native verification**; it introduces no
extra element-storage unknowns. Native third-node sensitivity, coefficient,
operator and complete-water-Jacobian checks must precede any applied history.

Keep maximum-principle, centroid-material, boundary switching, sensor/refinement,
physical validation and FS gates explicit. No production pin/app/manuscript change.

Evidence: Dropbox `Progress/23_A1_Element_Spatial_Assessment_2026-12-20`.

The [native frozen element probes](a1_element_native.md) now verify the
third-node arithmetic/edge expressions. Real-Soil derivatives and applied
histories remain separate gates; this is not spatial-method promotion.

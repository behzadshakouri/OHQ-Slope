# Applied A1 Soil/element derivative profile

The element exchanges now enter the actual native Soil water residual in an
explicit isolated research profile. Each node uses the original A1 storage,
pressure and conductivity laws, its source lumped volume, and physical elevation.
The nodal layer multiplier is 1; each triangle's centroid-selected multiplier
appears once in its exchange coefficient. Native three-node conductivity means
remain dynamic. No constitutive law or production pin is changed.

For saturated initial total head 10 m and closed natural boundaries, the
independent storage-residual Jacobian is

`J_ij = delta_ij/dt + S_ij/C_j`, `C_j=M_j*Ss`.

The existing candidate harness reads initialized native dt, verifies physical
initial storage/head and exact state/residual restoration, then compares Full
with this independent matrix. All initial pressures are well above saturation.

```sh
OPENBLAS_NUM_THREADS=1 python3 -m scripts.a1_element_water_jacobian \
  --source /path/to/isolated/candidate \
  --build /path/to/its/up-to-date/build \
  --registration /path/to/registration.json \
  --output /path/to/new/element-derivatives
```

Six controls cover coarse full/split (40 nodes) and fine full (264 nodes), each
at relative perturbations 1e-6 and 1e-7. All pass: maximum relative Full-matrix
error is 3.48e-10 versus the predeclared 2e-7 limit. Initial head error is at most
8.18e-14 m; initial storage and residual restoration errors are zero. All native
head operators pass the nonpositive-spectrum screen. Two focused tests preserve
the actual Soil laws/physical volume and prevent double layer multiplication.

Clean candidate source, jsoncpp, make-verified objects, harness/binary and the
new profile/template/factory/input hashes are retained. These are initial-state
derivative checks, not time integration or physical validation.

Saturated conductivity derivatives vanish. Endpoint/Full differences here are
finite-difference noise; their agreement cannot qualify unsaturated third-node
conductivity derivatives. The source's negative exchange coefficients,
maximum-principle failure and material-area errors remain open. Next are bounded
closed applied transients with independent continuous/discrete references, then
nonlocal unsaturated derivatives. No production app/pin or manuscript promotion.

Evidence: Dropbox `Progress/25_A1_Element_Water_Jacobian_2026-12-20`.

[Closed saturated pulse controls](a1_element_transient.md) now verify actual
native time integration, water/energy and refinement. Native extremum failure
is reproduced and remains open; unsaturated derivatives are not yet qualified.

[Unsaturated derivative controls](a1_element_unsaturated.md) now verify the
third-vertex conductivity terms. Full agrees; Endpoint fails these cases.
Nonlinear applied trajectories remain separate from initial derivative checks.

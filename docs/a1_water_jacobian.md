# Native A1 applied-water derivatives

This candidate-only audit combines the existing A1 Soil storage, pressure and
conductivity laws with the N3c dynamic layer-coordinate gradient/tensor link.
The physical storage and pressure law are preserved; conductivity and gradient
coordinates use the same layer-multiplier profile. The link applies its Darcy
flux to the water residual. Exterior boundaries are sealed, initial total head
is 10 m, and all cells remain well inside positive-pressure storage during the
small derivative probes. There is no time integration.

The isolated `d6dc823` engine candidate supplies complete water-residual
finite differences. The production pin is unchanged. An explicit A1 research
profile rejects changed Soil/gradient template bytes rather than bypassing the
older archived-polygon replay guard. A separate harness links only the candidate
Makefile's declared production objects, excluding `main.o`; `make -q`, clean
source revision, jsoncpp pin and source/object/harness/input hashes are recorded.

## Reproduce

```sh
OPENBLAS_NUM_THREADS=1 python3 -m scripts.a1_water_jacobian \
  --source /path/to/isolated/OHQ-water-jacobian \
  --build /path/to/its/up-to-date/console-build \
  --registration /path/to/registration.json \
  --derivative /path/to/mesh_derivative.json \
  --output /path/to/new/native-audit
```

NumPy and the candidate Qt6/C++ toolchain are offline research dependencies.
The script refuses an existing output directory. Six native derivative cases
cover original/agglomerated finest full-fit grids at relative perturbations
1e-6, 1e-7 and 1e-8, under a 125 s process cap per case.

For the independent N3d1 head operator `A` and physical capacity `C_i=V_i*Ss_i`,
the expected storage-residual Jacobian is

`J_ij = delta_ij/dt - C_i*A_ij/C_j`.

The harness reads actual native `dt`, checks native initial head/storage and
exact storage restoration, compares Full to this independently assembled matrix
at the established relative-to-maximum-scale tolerance 2e-7, and verifies
residual restoration within 1e-14. Endpoint is exported separately. Converting
Full back to a head operator independently checks its spectrum against N3d1.
This is an initial-state derivative test, not a claim that the complete native
water Jacobian is analytically exact for nonlinear or nonsmooth states.

## Verified result — 20 December 2026

All six native case/step checks pass. The unstable original finest/full operator
is confirmed by the actual A1 Soil/tensor residual, with largest eigenvalue
approximately **4.81032e6/day**. All three agglomerated controls pass the
nonpositive-spectrum screen. The already demonstrated negative off-diagonal
coefficients remain a separate spatial gate; no mesh gains monotonicity from
these derivative checks. Endpoint differs substantially from Full and cannot be
used as the complete derivative for these nonlocal expressions.

Four focused tests preserve the original storage/pressure/conductivity laws,
check physical capacity/reference matrix, enforce the template guard, and prevent
qmake object parsing from consuming following assignments. The initial harness
build failed because its object parser consumed later `DIST`/source lines; the
failed build log is retained. Parsing one logical assignment and validating
`.o` tokens fixes the harness build without modifying engine code or numerical
criteria. No native case had run before that correction.

Detailed matrices, actual errors, step comparisons, provenance and build failure
are retained in Dropbox `Progress/17_A1_Native_Jacobian_2026-12-20`.

## Next gate

The spectral failure is in the spatial operator, and Full confirms it. Increasing
Jacobian completeness or decreasing time step cannot stabilize that continuous
operator. Under a separate bounded plan, assess a consistent spatial correction
or admissible mesh treatment while retaining exact layer/tensor fields, physical
volumes, conservation and maximum-principle gates. Do not silently change the
reference equations, drop tangent correction, or declare the agglomerated grid
validated. Closed transient/refinement, sensor sampling and rain/ponding/seepage
controls remain; actual physical validation and FS UQ remain gated.

# Unsaturated native element derivatives

Eight initial-state controls now test real A1 Soil/element Full-water derivatives
on the 40-node mesh: both fits, uniform pressures -1 and -0.1 m, and relative
perturbations 1e-6/1e-7. Total head includes elevation, so uniform suction still
has the source gravity term. There is no time integration.

The independent storage derivative includes both contributions:

`dH_j/dX_j = 1/(V_j*theta'(h_j))`,

`dKy_j/dX_j = Ks*(dKr/dSe)/(V_j*(theta_sat-theta_res))`.

Each element residual differentiates its head gradient and its arithmetic mean
of all three nodal conductivities. The latter supplies third-vertex terms that
an endpoint-only link derivative misses. An independent five-point conserved-
storage residual check verifies the analytical matrix before native execution.
The source's independent retention exponents are retained.

```sh
OPENBLAS_NUM_THREADS=1 python3 -m scripts.a1_element_unsaturated_jacobian \
  --source /path/to/isolated/candidate \
  --build /path/to/its/up-to-date/build \
  --registration /path/to/registration.json \
  --output /path/to/new/unsaturated-derivatives
```

All eight pass. Analytical/five-point relative error is at most 1.59e-11;
spatial-Jacobian column-conservation residual is at most 2.48e-16 relative.
Native Full-matrix error is at most 1.01e-9 relative (criterion 2e-7). Removing
the storage-time diagonal for additional error reporting gives Full spatial
relative error at most **2.27e-9**. Endpoint spatial errors are **1.08–3.84%**;
all eight fail the same Full-matrix tolerance when evaluated with Endpoint.
The pinned Endpoint branch therefore remains unqualified for unsaturated use.

The explicit unsaturated render domain requires a candidate and an independent
nonlinear derivative payload matched to the physical initial heads/storage.
The harness now accepts an optional initial-head vector; old files retain the
10 m default. One additional native positive control verifies that fallback.
All nine native controls pass initial head/storage and restoration checks; maximum
head error is 8.18e-14 m, storage/restoration errors zero.

Three new derivative/gravity/domain tests and three existing profile regressions
pass. Two saturated default model/template/initial/reference files remain byte-
identical. Candidate source/object/harness/binary and profile hashes are retained.
No production engine, pin or app changes.

Next are bounded nonlinear applied trajectories with independent conserved-water
references, followed by boundary and actual-history integration. These derivative
checks do not close the source's extremum/material-area, saturation-switching,
physical-validation or FS gates.

Evidence: Dropbox `Progress/27_A1_Unsaturated_Element_Jacobian_2026-12-20`.

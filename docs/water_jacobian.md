# Isolated full water-Jacobian candidate

The production OHQ pin and console remain unchanged. This is an upstream-engine
candidate for offline verification of polygon expressions with nonlocal head
dependencies. `jacobian_assembly=Full` in the pinned engine controls transport,
not water. Refreshing its water matrix does not add the missing dependencies.

The patch adds `water_jacobian_assembly=Full` (default `Endpoint`) and
`water_jacobian_relative_step=1e-7`. All three water matrix assembly paths use the
same selector: the interpreted console main iteration, sparse rebuild and dense
rebuild. Generated kernels are outside this patch. Transport
assembly and the default endpoint water implementation retain their behavior.

For water residual F(X), the candidate evaluates each complete residual vector
at perturbed states, producing J_ij = dF_i/dX_j. It uses centered differences,
with a forward difference when a negative-storage probe would otherwise occur.
The perturbation scale is max(|X_i|, |past storage_i|, dt × baseline throughput_i,
1e-12) for storage and
max(|X_i|, 1) for an active availability factor; h is the selected relative step
times that scale. It divides by the actual representable perturbation. This
avoids the old absolute +1 m³ scale dominating tiny polygon cells. The
throughput term makes a zero-storage collector probe resolvable against its
inflow residual. Throughput is frozen at the unperturbed state for all columns.

Each probe invokes the native residual, including inflows, rigid balances and
availability rules, and globally invalidates expression caches. A final native
residual evaluation restores the unperturbed state, factors and throughput
scales. Constitutive/limiter switch points remain nonsmooth: finite differences
are diagnostic approximations and require step-sensitivity checks. The fixed
1e-12 storage scale floor is not a universal physical cell-capacity estimate.

## Reproduce without replacing the production engine

Apply the saved patch to an isolated checkout at the exact base in its metadata;
initialize jsoncpp at the pinned commit. Build its console out of tree using Qt6
qmake and make. Do not run the normal production builder against modified source.
The upstream regression test links against that candidate's console object files.

From the OHQ-Slope root:

```sh
python3 -m scripts.check_water_jacobian \
  --source /absolute/candidate/source --build /absolute/candidate/build \
  --archive /absolute/Dropbox/stress-study --output /absolute/new/check-folder

python3 -m scripts.water_jacobian_experiment \
  --source /absolute/candidate/source --binary /absolute/immutable/candidate-console \
  --archive /absolute/Dropbox/stress-study --output /absolute/new/replay-folder \
  --case near_sat_pulse_4x7_30s
```

The archive is `OHQ_Polygon_Stress_2026-12-14` in the established Dropbox native-2D
progress folder. Results belong in `OHQ_Water_Jacobian_2026-12-14`, outside git.
Existing output folders are refused. Native inputs must match archived models,
templates and rainfall before resource paths and explicit candidate settings are
changed. Native 120-second and process 125-second caps and accounting tolerances
are retained. Failed and partial histories are not padded into successful runs.

The native derivative test compares the skew-cell matrix with an independent
constant-conductivity operator, then with five-point residual derivatives; it
also covers rectangles, rigid balances, availability factors, zero storage and
near-compression Soil states. A rigid balance is not tested as a simultaneous
storage-availability unknown. The candidate is dense and costs two residual
vectors per unknown; complete derivatives do not guarantee affordable large runs.

A complete Jacobian cannot repair negative off-diagonal coefficients in the
current spatial flux correction. The native extremum counterexample, spatial and
time refinement, physical boundary/forcing registration and independent physical
validation remain separate gates before FS uncertainty analysis.

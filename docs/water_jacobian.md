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

## Colored assembly for the audited polygon renderer

The second candidate patch adds `water_jacobian_assembly=Colored` and an explicit
`water_jacobian_pattern` file. Apply patches 0001, 0002 and 0003 in order in the isolated engine
checkout. The production dependency remains unchanged.

For the current polygon/rainfall expressions, a water residual reaches at most
two link hops: a face reads its endpoints and their incident head averages.
`hydrology/polygon_sparsity.py` constructs a conservative support map, including
rain/excess blocks and availability factors. It accepts only the audited loaded
template bytes, supported block/link/source types and scalar assignments. It
rejects per-object expression overrides and other model commands. This is a
contract for this renderer, not dependency inference for arbitrary OHQ models.
Changes to the template hashes require a dependency review.

The engine groups columns with disjoint declared row supports. Each group uses
plus/minus complete residual evaluations, with each column's existing scaled
perturbation. A forward-only dry column stays at baseline in the minus probe.
The baseline residual restores state and caches as in Full. File validation
rejects invalid dimensions, duplicate/out-of-range rows and missing diagonals;
structural completeness must also be established. `--verify` compares every
Colored matrix against Full entry by entry and fails on disagreement/nonfinite
values. It adds the reference cost.

```sh
python3 -m scripts.water_jacobian_experiment \
  --source /absolute/candidate/source --binary /absolute/immutable/candidate-console \
  --archive /absolute/Dropbox/stress-study --output /absolute/new/colored-folder \
  --assembly Colored --verify --details --case near_sat_pulse_4x7_30s
```

The finest rainfall model has 362 total unknowns (294 soil cells plus surface and
excess collectors). Its conservative pattern uses 20 groups: 42 residual calls
per matrix instead of 726. This reduces assembly work; it does not establish
full-event runtime, spatial monotonicity or physical accuracy.

`--reuse-jacobian` separately selects OHQ's existing modified-Newton refresh
schedule instead of forcing a fresh matrix every iteration. Those runs are
labelled controls with a changed refresh schedule. They retain the equations,
space/time discretization, convergence/accounting tolerances and execution caps;
they are not exact-refresh archived replays.

Patch 0003 fixes the inherited verification-flag reload: it corrects the
unrecognized `bool` template spelling to `boolean`, and boolean settings become
Yes/No, which the previous numeric-only parser treated as zero. Verification is
now checked after the console's settings reload. With `--details`, confirm
`verify_jacobian : 1` and the `water Jacobian verification` events in the native
log; requesting a flag alone is not evidence that comparison ran.

## Explicit A1 profile

The [A1 initial-state audit](a1_water_jacobian.md) uses an independently guarded
Soil/tensor profile and a separate harness rather than extending the older
archived-polygon replay's template contract. Six Full derivative controls agree
with the independent physical-capacity operator; they confirm a spatially
unstable original finest/full case, so no production promotion follows.

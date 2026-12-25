# Fixed-staircase directional refinement

`validation.geostudio_fixed_mesh` subdivides a completed archived-flume native
case while keeping its stepped domain unchanged. It reuses the native OHQ
model renderer and pressure/balance extraction; it does not add a flow solver.
The source must use the sealed two-metre flume section, reviewed infiltration,
all exposed riser/toe outlets and the current pinned engine/binary.

```sh
python3 -m validation.geostudio_fixed_mesh /path/to/completed-case.json \
  --horizontal 2 --vertical 1 --engine-seconds 900 \
  --output results/horizontal-control.json
```

Repeat with factors `1,2` and `2,2` for vertical-only and combined controls.
Factors repeat column counts and/or multiply their layer counts; they do not
sample the original sloping ground again. Resolution is limited to 32 columns,
64 maximum layers and 300 active cells. The source time step, physical inputs,
output times and probe coordinates are retained by default. For an explicit
time-step control, add `--step-seconds 15`, for example. This changes only the
numerical maximum step, which must be finite, at least 6 seconds and no larger
than the source step. Source and selected steps are recorded separately;
previous outputs are never relabelled as a different-step simulation. Factors
`1,1` allow a time control without spatial subdivision. The native budget remains
bounded at 900 seconds; the source native model must be regenerated when
rerunning from moved files, rather than executing historical absolute paths.

Source geometry, outlet set, engine identity and completed status are checked
before solving. A completed result requires unchanged physical specification
and staircase area plus passed native conservation/ledger checks. Output status
is atomically recorded as running, completed or failed; existing results cannot
be overwritten. Raw model/log/export files remain in the adjacent `*_files`
folder. A failed/partial solve is not a completed refinement comparison.

For a separate early-window study, add `--duration-hours 2.5`. The requested
duration must be finite, at least 0.25 hours, strictly shorter than the completed
source, and end at an existing output time and a saved reference time for every
probe. This option requires an explicit rainfall schedule. It clips intervals
at the endpoint, retaining intensities and all preceding forcing, and clips the
reference series. It copies the inputs without changing the source file.
Material, initial state, boundaries and probe coordinates remain unchanged.
The output records source/selected durations, source hash and the hash of the
expected transformed specification. Default runs retain the full source duration.
The normal simulation resource limits still apply. A successful shorter run
only supports that window; it cannot replace a failed full-duration comparison
or establish drainage convergence.

To diagnose lateral redistribution on an unchanged completed connected case,
use `--horizontal 1 --vertical 1 --isolate-columns`. This explicit counterfactual
removes internal lateral soil links while retaining vertical links, rainfall,
all exterior seepage outlets and solver settings. It cannot be combined with
grid, duration or time-step changes. Source and selected connectivity are recorded;
an isolated case is rejected as a source for subsequent fixed-mesh controls.
Removing links seals internal interfaces and changes the physical problem.
The outcome diagnoses sensitivity to connectivity, not which baseline is more
accurate. Retained exterior outlets mean horizontal boundary outflow can remain.

Use identical physical probe coordinates to compare pressure histories. Unlike
cell counts should not be paired by index for moisture comparisons; use physical
mapping or a volume-weighted domain summary. Compare horizontal and vertical
effects on both resolution backgrounds. Numerical stability over a small matrix
does not prove convergence to zero cell size, accuracy of the staircase domain,
or physical validation. Comparing a subdivided staircase against a newly
resampled ground shape includes geometry, discretization and mapping effects.

Add `--resample-ground` for a reviewed alternative to the default subdivision:
instead of repeating each column's existing terrace height onto its new
sub-columns, this reuses `geostudio_native_case.run_case`'s own cell-centre
resampling of the true archived ground profile (`column_cells=None`) at the
target column/layer count. It must be used alone, with the source step and
full duration retained; `--isolate-columns`, the lateral diagnostics and any
step/duration override are rejected alongside it. Because resampling
deliberately changes the staircase area toward the true archived polygon
area, it does not reuse the ordinary "area unchanged from source" gate:
instead the result's area must land no farther from the true polygon area
than the unrefined source already was, and the resampled grid must still
respect the 300 active-cell bound. A 24 December 2026 study found this
genuinely reduces shape error and wetting-phase RMSE against archived
SEEP/W at the probes on the sloped face (roughly 35-45%), while leaving
probes on the flat crest/toe benches (where no shape error exists) almost
unchanged — see `Progress/03_Native_2D/OHQ_Resampled_Horizontal_2026-12-24/`
and `OHQ_Staircase_Shape_Discrepancy_2026-12-24/` in the research Dropbox.

`python3 -m unittest discover -s tests -p test_fixed_mesh.py -v` checks area and
terrace preservation, resource/input guards and durable failure reporting.

For read-only wetting-front inspection after a mesh study, see
[saved-field probe diagnostics](probe_diagnosis.md). It recovers the existing
mapper weights and compares aligned projections without rerunning OHQ.

For optional native link-flow observations, an explicit connector-averaging
control, and bounded continuation with seam validation, see
[lateral and continuation diagnostics](lateral_diagnostics.md).

For a read-only check of the original polygon, clipped-cell feasibility,
staircase shape discrepancy and face geometry, see
[polygon geometry preflight](polygon_mesh.md). It is not a native flow adapter.

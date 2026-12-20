# External reference backends

OHQ-Slope can now replay the supplied A1 numerical model and normalize the
supplied A1/GeoStudio pressure histories. These tools run offline alongside the
native OHQ workflow. They do not change the app's engine or register a model as
physically validated.

## Run the available workflows

Use Python from the repository root. `SOURCE` is the extracted package folder,
not an archive. Paths are supplied explicitly; no Dropbox path is hard-coded.
Choose a new output directory for each run. Results and copied solver snapshots
belong outside git, preferably in the research Dropbox workspace.

```bash
python3 -m validation.external_cases inventory \
  --source /path/to/code_packages --output /path/to/review/inventory.json

python3 -m validation.external_cases run-a1 \
  --source /path/to/A1_validated_code/A1_validated_code \
  --python /path/to/compatible/python --fine \
  --output /path/to/review/a1_wrapped

python3 -m validation.external_cases import-a1-shipped \
  --source /path/to/A1_validated_code/A1_validated_code \
  --output /path/to/review/a1_shipped

python3 -m validation.external_cases compare \
  --left /path/to/review/a1_wrapped --right /path/to/review/a1_shipped \
  --left-variant full --right-variant full \
  --output /path/to/review/replay_comparison.json

python3 -m validation.external_cases geostudio-readiness \
  --source /path/to/Calibration_package_final \
  --output /path/to/review/geostudio_readiness.json

python3 -m validation.external_cases import-geostudio \
  --source /path/to/Calibration_package_final \
  --output /path/to/review/geostudio_earlier_export
```

The A1 worker needs NumPy and SciPy in the chosen interpreter; the normal app and
all import/comparison commands remain standard-library only. The tested local
worker environment is Python 3.10.12 / NumPy 1.21.5 / SciPy 1.8.0. The wrapper
sets `PYTHONNOUSERSITE=1` to avoid incompatible user-site packages and limits BLAS
threads. It installs nothing. Choose an interpreter whose own environment has
compatible dependencies. `--timeout` defaults to 300 seconds and terminates the
numerical worker on expiry, retaining a failed manifest and log.

`run-a1` explicitly executes the supplied `richards2d.py` in a subprocess. This is
process/environment separation, not a security sandbox. Only use a reviewed
source package. It copies the solver, parameter file and required observations
to the output snapshot. It does not execute author calibration/report scripts,
load pickles, modify the originals or generate Word/Excel reports. Source and
wrapper hashes, runtime versions, parameters, mesh settings, mass-error diagnostics,
raw sampled pressures, transformed pressures and reference FS assumptions are
retained. Output directories and source trees must be disjoint.

## History contract

Every completed normalized run contains `history.csv` and `manifest.json` with
schema `ohq-slope.reference-history.v1`, an explicit case ID, backend label, state,
source provenance and history SHA-256. The CLI creates these manifests. Histories
use these exact columns:

| Column | Meaning |
|---|---|
| `time_h` | Nonnegative time in hours, strictly increasing within each series |
| `quantity` | `pore_pressure` or `factor_of_safety` |
| `location_id` | Registered sensor ID, or `slope` for the A1 FS calculation |
| `variant` | Explicit realization/fit/operator label |
| `unit` | `kPa` for pressure, `1` for FS |
| `value` | Finite signed value; negative pressure is retained |

A1 variants `full`, `split`, and optional `fine` apply the author's sensor-pressure
clipping and reference FS equation. Their `_raw` variants contain signed
interpolated pressure only. `observations` contains pressure observations and the
paper's **calculated FS target**, not a direct measurement of FS. The A1 worker
matches the original solver defaults, including full-fit 40×12 and finer 72×20
mesh settings; the FS baseline remains derived from the target before 8 h.

`scores.json` separates full-record fit, calibration through 20 h and holdout
strictly after 20 h. With `--fine`, it also reports fine-minus-coarse differences.
It does not implement the author bootstrap/plots, a physical validity verdict or
predictive interval coverage. Original author entrypoints remain available
externally when their additional dependencies are installed.

The GeoStudio importer keeps 0 h in the history and checks the earlier-run
identity against per-point RMSE for t>0, matching the supplied log convention.
Its manifest explicitly records `selected_final_run=false`. The importer is not
a solver replay. `geostudio-readiness` reads scripts without executing them;
local core-module presence alone cannot establish a runnable complete model, so
full replay remains disabled until its missing inputs and portable entrypoint
are reviewed.

Comparison requires equal registered case IDs, matching time/location/quantity
keys and unmodified history hashes. It never interpolates, converts units or
pools pressure errors with FS errors. Signs are left minus right. Optional
`--after-h` is exclusive; `--through-h` is inclusive. Select matching variants
explicitly: comparing transformed and raw pressures is an intentional diagnostic,
not equivalent sensor scoring. Case IDs express registration, not independent
proof of physical equivalence.

## Native OHQ mapping: next scientific implementation

| Requirement | External A1 behavior | Native work required |
|---|---|---|
| Geometry | Inclined base, clipped tips, crest-only rain | Map the actual physical polygon and boundary lengths; do not substitute the Liu staircase |
| Retention | Independent m=0.63, n=2.7, alpha=0.24 kPa⁻¹; theta=por×[0.25+0.67 Se] | Native Soil currently ties m=1−1/n and uses its own near-saturation transition; match curves with a reviewed custom JSON component before translating fitted values |
| Unit conversion | Ks in m/h; head in m; pressure in kPa using 9.81 | OHQ conductivity uses m/day (multiply by 24); alpha in m⁻¹ is 0.24×9.81; preserve pressure conversion in exported probes |
| Conductivity | Kx/Ky=Ka, absolute-elevation layer multipliers | Register directional flow and each layer region, checking face transmissibility and layer interfaces |
| Storage/IC | Uniform suction; additional Ss only at positive head | Verify the complete theta/head and compressible-storage law, not only initial theta |
| Surface | Fitted crest cap; active seepage on slope/truncated toe | Reproduce boundary switching, rainfall support and accepted-flow ledgers; clarify the 1.5% prescribed-amount difference |
| Observation | Interpolation then pressure clipping | Keep both raw and transformed probe histories; apply the identical declared comparison operator |
| Stability | Target-derived baseline; absent P1 retains divisor two | Retain as reference diagnostic; use independently verified OHQ/infinite-slope or Bishop mechanics for native claims |

The current native polygon diagnostics, corrected flux and water-Jacobian work
are reusable foundations, but they do not yet establish this inclined-base,
anisotropic, layered, ponded A1 problem. No executable native A1 JSON is emitted
until those requirements are implemented and checked. Once native runs satisfy
them, their exporter can use `reference_history.row` / `write_history` and the
same manifest contract for direct comparison. No native A1 result exists yet.

## Script dispositions and supervision

`inventory` assigns all 22 supplied Python scripts a role. Numerical kernels are
wrapped, existing calibration/report entrypoints remain external, common loaders
and comparison routines are replaced by strict repository interfaces, and mesh
helpers await a complete GeoStudio package. New/unrecognized scripts are marked
unclassified, never silently approved. See the [task plan](plans/reference_integration.md)
and [reference-case limitations](external_reference_cases.md).

Only new adapter code is licensed as OHQ-Slope code. Referencing an external
solver does not relicense it. Do not vendor supplied source or data until its
redistribution terms are established.

The first native bridge component is now available: [A1 material equations and
native scalar checks](a1_material.md). Retention, elastic storage and directional
conductivity match at the material points; spatial/transient connector and
boundary parity remain separate open tasks.

Native bridge evidence now includes [saturated pairs](a1_pair.md),
[nonlinear unsaturated pairs](a1_unsaturated.md), [saturated spatial controls](a1_spatial.md),
[wet/dry crossing controls](a1_transition.md) and [unsaturated steady spatial
controls](a1_steady_space.md). These are scoped implementation/numerical checks;
full native A1 geometry/boundaries and physical validation remain open.

The [actual A1 source registration](a1_registration.md) now supplies both fits,
exact geometry/material regions, boundary support and physical sensor ownership.
It is explicitly non-executable while tiny-cell, skew, pressure interpolation
and rain/seepage/transient gates remain open.

[Native layer-compatible tensor diagnostics](a1_tensor_frozen.md) now evaluate
gradients and corrected internal flux expressions on both actual mesh families.
They apply no water flow; operator/Jacobian and transient/boundary gates remain.
For signed geometric squares, use explicit multiplication: the pinned console's
legacy `^` protects negative bases and is not ordinary signed integer power.

The [actual A1 applied-operator audit](a1_operator.md) now preserves constants
and water algebraically but exposes nonmonotonicity on both mesh families and a
positive eigenvalue on the original finest/full case. Native Full-Jacobian
confirmation and spatial-method review precede actual-case transient promotion.

[Native A1 point sampling](a1_sampling.md) now reconstructs total head at all five
physical sensor locations and exports raw/clipped pressure separately. Forty-eight
manufactured cases pass; P1 observations and nonlinear transient/spatial gates
remain open. The [spatial options decision](a1_spatial_options.md) prevents a
silent two-point or time-step substitution for the diagnosed spatial problem.

[Local saturated crest-cap controls](a1_crest_cap.md) now verify the actual Soil
capacity with finite rain/excess ledgers and independent BE/continuous references.
Eighteen cases pass; this is neither FEM active-set reproduction nor surface
pond storage, and unsaturated/full-case boundary gates remain open.

[Registered A1 rainfall support](a1_rainfall_map.md) now distinguishes projected
crest load from the explicit truncated-wedge corner term. Twelve native ledger
controls pass with separate conventions; infiltration/cap coupling and exact FEM
nodal distribution are not implied.

[Inclined A1 boundary algebra](a1_boundary_flux.md) now passes2,144 frozen
face/field probes in twelve native batches, including anisotropic cross terms,
one-way slope/left and impermeable base/right faces. Evolving Soil/gradient
coupling and unsaturated/full-history checks remain separate.

[Dry cap-limited A1 wetting](a1_unsaturated_crest.md) now passes six actual-Soil
negative-pressure controls with dynamic K and independent continuous/implicit
references. This qualifies local unsaturated cap behavior, not saturation
switching, spatial histories or physical validation.

[Source-compatible A1 elements](a1_elements.md) provide an offline conservative
P1 assessment against guarded original geometry. Energy/source parity passes;
monotonicity/material-resolution and native JSON feasibility remain open.

# A1 native sensor-pressure operator

Containing-cell ownership alone does not define sensor pressure. The frozen
sampling control reconstructs total head at each physical sensor with the
native layer-coordinate gradients, then subtracts the sensor's elevation:

`H_p = H_c + gradient_x*(x_p-x_c) + gradient_r*(r(z_p)-r(z_c))`

`raw_pressure_kpa = 9.81*(H_p-z_p)`

The native sensor resistance coordinate uses the shared `material_j` profile,
rather than precomputed nominal coordinate values. A separate positive-part
observation gives `clipped_pressure_kpa = max(raw_pressure_kpa,0)` for comparison
with the supplied source output. Raw negative pressures are retained. Clipping
is an observation convention and does not alter the head field or a water law.

The current point must have one physical containing cell; ambiguous/false owners
are rejected. The original registration and mesh derivative remain unchanged.
All five sensor positions are evaluated, including P1, whose physical position
is known but whose source pressure observations remain unavailable.

## Run the bounded control

```sh
python3 -m validation.a1_sampling \
  --registration /path/to/registration.json \
  --derivative /path/to/mesh_derivative.json \
  --output /path/to/new/sampling-checks
```

There are 48 frozen native cases: two mesh families, three grids, two fits and
four manufactured fields. The fields include layer-vertical/mixed gradients and
constant head 2.13 m, which places P1 above zero pressure, P2 exactly at zero and
P3–P5 below zero. Flow stays zero; the anchors are expression probes, not actual
soil storage. This is point-operator verification, not a transient prediction.

## Verified result — 20 December 2026

All 48 cases pass. Head error is at most 3.56e-15 m; raw and clipped pressure
errors are at most 4.27e-14 kPa. Anchor head drift is zero. Using the containing
cell's own pressure instead of reconstructing the physical sensor pressure
would introduce up to 8.632 kPa bias in these manufactured tests. This is a
controlled operator error, not an observed experimental residual.

Three new focused tests cover dynamic material-coordinate expressions, unique
physical owners and actual native layer-compatible sampling. Four existing
frozen tensor tests pass after extracting their renderer for reuse; two exact
old/new model-byte comparisons confirm the refactor preserves its legacy models.

The initial inline `_max(raw;0)` observation was split by the OHQ script parser
at its semicolon. The failed test log and a persistent reproduction are retained.
Equivalent unary `_pos(raw)` gives the same positive-part mathematical operation
without that command delimiter; no physics or scoring tolerance changed.

## Limits and next work

Exactness on manufactured layer-compatible fields does not prove convergence
for arbitrary nonlinear wetting fronts. Retain raw and clipped variants in future
histories, assess sensor/grid/time sensitivity, and keep the missing P1 series
explicit. The [spatial-method gate](a1_spatial_options.md) remains open. Rainfall
support, ponding/head cap and one-way inclined seepage can be tested separately
before full-case history comparison. No production app/pin or manuscript changes.

Evidence: Dropbox `Progress/18_A1_Spatial_Options_and_Sampling_2026-12-20`.

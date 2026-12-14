# Offline polygon rainfall boundary

`hydrology.polygon_rainfall` extends the [corrected polygon diagnostic](polygon_mesh.md)
with vertical rainfall on the upper profile. This is an offline hydrology
diagnostic; the browser and FS workflows do not select it. It has no ponding,
evaporation, surface routing, side drain or imposed external water supply.
The flat base and vertical end faces are explicitly sealed. These are test
boundary roles, not a verified interpretation of an experimental installation.

## Geometry and flux

The supplied polygon is retained exactly. Concave clipped cells are split at
their interior vertex x coordinates into convex profile pieces. Areas and
exterior perimeter must close; internal faces are shared once. Active-cell
limits apply after splitting. This is necessary when the centroid of a
concave cell lies beyond a short boundary-face plane: taking an absolute
normal distance would reverse its physical meaning.

For unit out-of-plane thickness, each upper face has true area `A`, horizontal
rainfall area `Ap = |delta_x|`, midpoint elevation `zf` and upward outward
normal `n`. With cell centroid `xc`, face midpoint `xf`, `d=xf-xc`,
`dn=d·n>0`, `t=d-dn*n`, cell total head `H` and reconstructed gradient `g`,
the zero-pressure inward Darcy capacity is

```text
R  = rainfall_m_per_day * Ap
C0 = Ks * A / dn * (zf - H - t·g)
E  = max(0, R - C0)
Qnet = R - E = min(R, C0)       positive into soil
```

The saturated interface conductivity `Ks` matches the existing
[reviewed column boundary](reviewed_surface.md). This is a constitutive choice,
not an independently established infiltration capacity for a real slope.
When rain limits the flux, implied face pressure is
`H + t·g + R*dn/(Ks*A) - zf <= 0`. Otherwise face pressure is zero and excess
leaves. Negative capacity permits exfiltration even when rain is zero.
With affine H=z (zero pressure everywhere), the exact gravity limit is
`C0=Ks*Ap`; using true sloped area for rainfall would supply too much water.

The flux/head switching principle is described in the
[primary HYDRUS boundary documentation](https://www.pc-progress.com/en/OnlineHelp/HYDRUS3/WaterFlowBoundaryConditions1.html).
This project does not run HYDRUS or reproduce its full atmospheric boundary
algorithm. There is no evaporation/suction cutoff or reinfiltration of runoff.

## Native assembly and accounting

The adapter reuses native `Soil`, the corrected internal JSON links, the existing
reviewed rain link and excess collector. Each ground face has a zero-storage
Catchment of area `Ap`. Its rain link delivers gross `R` to the owning soil
cell. A new JSON link removes `E` to a cumulative collector whose area is also
`Ap`. That collector reads precipitation to calculate the partition; it has
no precipitation balance inflow, preventing a duplicate rain source.

The soil block's storage-equivalent `area*depth` remains exact clipped volume;
its `area` is never used as rain-catchment area. Boundary links do not define
gradient RHS quantities, so they do not change the internal least-squares
stencil's `.v` averaging count. Native interpreter evaluation, strict Newton
controls and the existing process limits remain in use. The
[source/stress audit](polygon_stress.md) identifies an endpoint-only water
Jacobian despite the requested `Full` transport setting; wider water-gradient
derivatives require a separately verified engine extension.

Every accepted native time is checked against independent scheduled rainfall:

```text
initial soil water + cumulative rain
  = soil water + surface water + cumulative excess
```

Additional checks integrate endpoint internal and boundary rates separately
for each soil cell, compare rain-rate integrals with scheduled rain, compare
each collector with its own excess-rate integral, and check the instantaneous
`R-E=min(R,C0)` partition. Initial rate placeholders are excluded. States are
not clipped. Surface storage should remain zero; collector increments should
be nonnegative within tolerance. `errors.partition` has units m³/day; the
other error entries have units m³. Thresholds are 1e−10 in those respective
units for these diagnostics; passing does not establish physical accuracy.

Excess combines rejected rain and soil exfiltration. It is not a routed runoff
hydrograph. Reported net boundary input can be negative during exfiltration.

## Run and verify

Provide JSON containing `polygon_m` vertices and a complete column-style `spec`
with `formulation=cell_centred`, `surface_boundary=reviewed_infiltration` and
`base=sealed`. Optional top-level `total_head_m` initializes a manufactured
constant-total-head state, including native compression where admissible.
Polygon geometry and discretization come from `polygon_m` and the explicit
column/layer counts. Column-style `depth_m` and `cells` are retained for shared
specification validation; the returned polygon mesh defines actual cell
volumes and elevations in this diagnostic.

```sh
python3 -m validation.polygon_rainfall inputs.json --columns 4 --layers 7 \
  --step-seconds 30 --output results/polygon-rain.json
python3 -m unittest discover -s tests -p test_polygon_rainfall.py -v
```

A small synthetic input is supplied as `models/polygon_rainfall_diagnostic.json`;
it is not an experimental case. Run it with the first command above in place
of `inputs.json` and keep the default 4×7 background.

Use a new output path for every run. Failed outcomes and generated native
inputs/logs are retained. The JSON result records source/input/build hashes,
geometry, explicit boundary roles, accepted-step raw observations and all
accounting criteria. Geometry/preflight and constitutive gates can reject a
case before a native solve.

Checks cover projected rain volume, concave-cell rejection/splitting,
native affine surface capacity, dry equivalence to sealed flow, intermittent
rain, no-rain exfiltration and comparison with the existing rectangular native
reviewed boundary. These do not establish general positivity, wetting-front
accuracy, spatial convergence, long-event robustness or experimental agreement.
Those gates precede physical use and FS uncertainty analysis.

The [stress and maximum-principle audit](polygon_stress.md) now records
accepted-state applied versus unscaled internal flows and supplies a native
linear-diffusion counterexample to unconditional head-bound preservation.
The corrected formulation remains a diagnostic while its stabilization and
nonlinear/independent accuracy gates are assessed.

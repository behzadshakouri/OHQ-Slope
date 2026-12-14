# Polygon geometry preflight

`validation.polygon_mesh` inventories the intersection of a supplied, simple
x-monotone soil polygon with Cartesian boxes. It returns cell areas and area
centroids, paired shared faces, exterior segments, probe-containing cells and
resource feasibility. It does not render an OHQ model or interpolate pressure.
The intended section has a flat base and a single continuous ground profile.
It is not a general disconnected-domain mesh generator.

```python
from validation.polygon_mesh import preflight
geometry = preflight(polygon_vertices, columns=16, layers=28, probes=positions)
assert geometry['within_cell_budget']
```

All candidates retain the original polygon. Area and boundary-length closure
are checked; partial shared faces are split at polygon/grid corners. The
existing 32-column, 64-layer and 300-active-cell limits are reported, with
over-budget candidates retained as geometry diagnostics. No run limit changes.

`staircase_difference` reports both signed area change and symmetric-difference
area. A terrace can have the correct total area while having the wrong shape.
Refining cells on that same terrace does not reduce that shape discrepancy.

Clipped cells can have small volumes and centroid offsets tangential to shared
faces. The preflight records the face nonorthogonality and a direct affine-head
check: for K=1 and H=x or H=z, compare the exact normal flux with a two-point
centroid-head difference divided by projected normal distance. A nonzero
discrepancy demonstrates that this proposed stencil is not linear-exact on
those faces. This is an analytic geometry check, not an OHQ benchmark.

Do not feed these polygons to `hydrology.native_grid`, whose storage geometry,
links, boundaries and sampler assume equal-height aligned rectangular cells.
A native adapter needs verified storage/head semantics, a consistent face-flux
treatment, small-cell handling, reviewed slope-boundary accounting and a
physical-coordinate interpolator. Require rectangular-equivalence, sealed
hydrostatic, affine constant-K and rainfall/collector-conservation checks before
using such an adapter for a physical slope or FS uncertainty.

Run `python3 -m unittest discover -s tests -p test_polygon_mesh.py -v`.

## Native verification foundation

`hydrology.polygon_diagnostic` now assembles **sealed diagnostic** polygon cells
in the pinned OHQ interpreter. It derives a JSON template from stock `Soil`,
retaining its storage, retention, compressibility and conductivity equations.
For unit out-of-plane thickness, `area*depth` equals the exact clipped-cell
volume. `depth` is the cell bounding height and `area` is volume divided by that
height; neither is a rainfall-collection area. The explicitly supplied centroid
elevation defines total head, rather than the stock block-top convention.
The initialization criterion admits the same compressive states as native
evolution, with residual < theta < 1 and no water-content clipping.

Internal links are single shared OHQ balances with arithmetic adjacent
conductivity. The projected-distance two-point formula is **not consistent
for general skew faces**. Accordingly, skew meshes are restricted to a supplied
constant-total-head equilibrium check. Non-equilibrium skew initialization and
all rainfall requests are rejected. This verifies storage and the hydrostatic
limit, not transient accuracy. Orthogonal sealed redistribution is permitted
and compared against the existing native rectangular grid.

Supply a local JSON file containing `{"polygon_m": [[x,z], ...]}` and run:

```sh
python3 -m validation.polygon_native geometry.json --columns 4 --layers 7 \
  --total-head-m 1.5 --output results/polygon-sealed.json
python3 -m unittest discover -s tests -p test_polygon_native.py -v
```

The report records native accepted-step observations, geometry, conservation,
head drift, face flows and source/build hashes. Limits remain 300 active cells,
32 columns, 64 layers and the existing bounded native process allowance.

`sample_pressure` reconstructs pressure at physical coordinates using local
centroid triangles. It reproduces affine fields, rejects triangles crossing
outside the soil, and rejects points outside the physical polygon. A point
outside local centroid triangles requires explicit extrapolation; signed
weights and an `extrapolated` flag are retained. There is no silent boundary
clamping. This is a diagnostic interpolation rule, not a positivity-preserving
flow scheme or validated sensor-response model.

The next gate remains a conservative, consistent skew-face formulation in
native JSON (or a separately verified upstream extension), with constant-K
affine flux checks. Small-cell dynamics, physical boundary roles, projected
rainfall/collector closure and transient refinement must follow before this
geometry can replace the existing flume solver. No polygon rainfall mode has
been added to the app.

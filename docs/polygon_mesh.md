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

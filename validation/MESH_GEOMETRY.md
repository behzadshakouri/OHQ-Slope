# validation.mesh_geometry: mesh / boundary-group / monitoring-point plots

Renders the slope mesh, its named boundary-condition groups, and the 12
monitoring-point locations, reading four already-delivered CSVs directly
(`mesh_nodes.csv`, `mesh_elements.csv`, `mesh_boundary_edges.csv`,
`monitoring_points.csv` inside a `Calibration_package_final`-style folder).
No mesh is generated and nothing is solved; see the module docstring for why
the original `figs12.py` (legacy pickle) and `lattice.py`/`twozone.py` (mesh
generation) stay out of scope.

```bash
python3 -m validation.mesh_geometry \
  --source /path/to/Calibration_package_final \
  --output /path/to/review/mesh_report
```

Writes `manifest.json` (source hashes, node/element/boundary-group/point
counts), `mesh_overview.png` (full domain) and `mesh_detail.png` (zoomed to
the slope face). Output and source directories must be disjoint. A boundary
group name the code doesn't recognize, or a node id an element/boundary edge
references but `mesh_nodes.csv` doesn't define, raises rather than silently
rendering a wrong picture.

Tests: `tests/test_mesh_geometry.py`.

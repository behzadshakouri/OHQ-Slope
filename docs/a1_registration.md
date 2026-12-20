# Actual A1 hydrology registration

`validation.a1_registration` now registers the reviewed external A1 source case
for native development. It parses numeric metadata with AST only: supplied
Python is **not executed**, and no NumPy/SciPy or built OHQ engine is required.
Unknown solver/driver hashes and unmapped parameters are rejected for review.

```bash
python3 -m validation.a1_registration \
  --source /path/to/A1_validated_code/A1_validated_code \
  --output /path/to/new/registration.json
```

The output is `ohq-slope.a1-registration.v1` for case
`xu2022_a1_rainfall`, with `preflight_only=true` and
`ready_for_native_forward=false`. It contains both supplied fit parameter sets,
source hashes, explicit unit conversions and unresolved forward-model gates.
It is not an executable native rainfall model or a physical-validation result.

## Geometry, materials and initial conditions

The actual modeled domain retains the source's inclined base and clipped tips:
x=0.4–16.6 m, shoulder x=7 m, height 5.7 m and base z=x×5.7/16.9. The polygon
area is 28.1616618766 m², compared with 28.215 m² for the ideal untruncated
triangle. Unit width is 1 m; no staircase replacement is made.

Grid edges include the shoulder and exact horizontal material boundaries at
z=2.5, 3.9 and 5.0 m. Optional nonuniform edges extend the existing polygon
preflight without changing default-grid output. Native-development grids have
39, 98 and 182 active cells; all stay within the unchanged 300-cell budget.
Every cell belongs to one physical material region; no conductivity averaging
across mixed cells is silently chosen.

Both `full` and `split` fits retain source Ks/Ka/porosity/suction/layer multipliers
and crest cap. Conductivity converts m/h to m/day; independent retention m and
positive-head storage use the verified A1 material bridge. Initial heads are
−1.8272954/−1.8364960 m and total initial water storage 3.8051035/3.3326084 m³.
Partition and region volumes reproduce the registered initial storage.

## Boundary and sensor support

All exterior faces are labeled: inclined base/right wall sealed; sloping face
and left truncated wall seepage; flat crest rainfall with the fitted cap.
These are registered definitions, not implemented boundary switching.

Three rainfall conventions remain distinct:

| Support | Potential prescribed rate, m³/h per unit width |
|---|---:|
| Geometric clipped crest only | 0.2880 |
| Source FEM crest plus extra corner nodal term | 0.2925 |
| Ideal untruncated crest | 0.2970 |

The source adds 0.0045 m³/h at the right crest corner for half the missing wedge.
That point contribution is registered separately; it is not silently spread as
uniform physical rain. The source-reference convention is the default intended
for eventual numerical comparison. Accepted infiltration and runoff/seepage
ledgers are still future forward-model outputs.

All five source sensor positions are inside the polygon and owned by cells at
all three grids. P1 remains a physical diagnostic location with no A1 pressure
observation. Coordinates are source figure-derived values. Ownership does not
define pressure interpolation: raw head/pressure and the author's clipped
comparison operator are separate registered requirements.

## Quality finding and next implementation

The preflight reveals roughly 56° maximum face nonorthogonality and minimum box
fractions 3.73e-5, 1.12e-4 and 2.24e-4. These tiny clipped cells and skew geometry
are explicit reasons not to promote this registration to executable use.

Next N3b is a bounded conservative tiny-cell/agglomeration assessment within
material regions, preserving the physical polygon, material volumes, boundary
support and sensors. Then qualify affine/tensor gradient/flux behavior and
native transient/boundary accounting. No physical boundary or source rain is
moved to hide a mesh problem. The N2d pressure time uncertainty also remains.

Five registration/explicit-edge tests and four existing geometry tests pass;
six legacy geometry cases have exact default-output data equality. The actual
registration passes its frozen area, perimeter, material, storage, rainfall,
probe and source-preservation gates. No hydrology experiment was rerun.
Research JSON, schematic and review evidence are in Dropbox's
`Progress/13_A1_Case_Registration_2026-12-20`.

The [conservative mesh-preparation derivative](a1_mesh_quality.md) now passes
its area/material/volume-support gates. It removes tiny cells but increases
maximum skew, so the original grids remain comparison candidates and tensor/
gradient/forward qualification remains open.

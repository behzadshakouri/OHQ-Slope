# Conservative A1 tiny-cell preparation

N3b derives a separate geometry candidate from the [actual A1 registration](a1_registration.md).
It preserves the canonical registration and does not run native hydrology.

```bash
python3 -m validation.a1_mesh_quality \
  --registration /path/to/registration.json \
  --output /path/to/new/mesh_derivative.json
```

## Fixed merge rule and conservation

Each grid's target area is frozen at 1% of its **input** mean cell area. Smallest
cells are considered first. A merge needs a face neighbor in the same material
region and a convex hull whose area equals the sum of the original polygons.
A concave union is rejected rather than filling a gap. Among legal neighbors,
the rule selects the longest shared face, then larger neighbor area, then a
stable source ID. No threshold changes or physical boundary movement occur.

Every output cell retains its source members. Unresolved cells are reported
explicitly if no legal merge remains. Topology is rebuilt through the shared
polygon-face routine, with exact geometry/material areas, first moments,
perimeter, boundary-role lengths, source rain, initial water storage and probe
ownership checked. Point-rain ownership is remapped without changing its rate.

`box_fraction` retains the sum of member **original nominal box areas** as its
denominator. The volume gate uses actual cell area relative to the frozen input
mean; it is not passed merely by redefining a cell's bounding box. A separate
geometric-bounding-box fraction is recorded for merged cells.

## Actual-case outcome

All three predeclared geometry preparations pass:

| Input → output cells | Merges | Minimum area / input mean | Maximum face skew |
|---|---:|---:|---:|
| 39 → 37 | 2 | 3.97% | 74.82° |
| 98 → 95 | 3 | 1.11% | 60.53° |
| 182 → 179 | 3 | 1.23% | 69.29° |

All exceed the fixed 1% minimum-area target. Maximum total/material area errors
are ≤7.11e-15/5.33e-15 m², first-moment error ≤5.69e-14 m³ and perimeter/boundary
length errors ≤7.11e-15 m. Initial storage errors ≤2.23e-15 m³; rain-rate errors
are zero at recorded precision. All five sensors and the extra corner source
retain physical ownership. Materials and original source IDs are conserved.

**The tradeoff remains explicit:** maximum skew rises from about 56° to the
values above. Removing tiny volumes is not proof of better flux accuracy or
forward readiness. The existing full-neighbor geometric LS stars have full rank
and maximum condition numbers 19.16–21.34, but this does not qualify
material-interface gradients or anisotropic tensor fluxes.

Five merge tests, four existing geometry tests and five registration tests pass.
Nine baseline comparisons, including all three actual nonuniform meshes, have
exact preflight-data equality after extracting the common topology routine.
No native experiment or broad test suite was repeated. All originals and the
canonical registration remain unchanged. Research evidence and the inspected
before/after schematic are in Dropbox's
`Progress/14_A1_Mesh_Agglomeration_2026-12-20`.

## Next gate

The output remains `ready_for_native_forward=false`. N3c must qualify
case-specific tensor/skew reconstruction, including fields compatible with
horizontal conductivity jumps. A frozen affine-flux check is distinct from
applied transient exchange, pressure interpolation and rain/cap/seepage
accounting. Keep the N2d pressure time error visible and retain the original
mesh as a comparison candidate rather than assuming agglomeration is always
more accurate.

The [frozen native layer/tensor expression gate](a1_tensor_frozen.md) now passes
for both original and agglomerated candidates. Applied exchange/Jacobian,
transient stability, sampling and external boundary qualification remain open.

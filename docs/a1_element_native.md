# Native JSON element and third-node conductivity probes

The element route now computes each triangle's arithmetic mean conductivity in
native OHQ JSON, including its third node. Each triangle has three separate edge
links with a unique endpoint-sum quantity `tri_probe_e = Ky.s+Ky.e`. A vertex
has exactly two links carrying that quantity; its native expression
`tri_mean_e = (2*tri_probe_e.v-Ky)/3` therefore gives `(Ky_a+Ky_b+Ky_c)/3`.
Other triangles' links lack that quantity and do not enter its average. Generated
node/link types provide these properties without extra storage unknowns.

A triangle edge uses

`T_ij = -M_e*tri_mean_e*(Ka*Ae*b_i*b_j+Ae*c_i*c_j)`

and observes `Q_ij=T_ij*(H_i-H_j)`. Applied `flow` is zero. These are frozen
expression probes with unit storage anchors, not evolving Soil or water balances.
Signed coefficients are retained; they are element exchanges, not guaranteed
positive physical face conductances.

## Verified controls

```sh
python3 -m validation.a1_element_native \
  --registration /path/to/registration.json \
  --output /path/to/new/frozen-element-controls
```

Sixteen native cases cover the source-compatible 40-node/56-triangle coarse
mesh, both fits, four head fields and uniform/spatial nodal conductivity patterns.
No triangle mean is supplied to native inputs. Independent references use all
three nodal values and weak-form gradient assembly, with an additional uniform
source-stiffness residual comparison.

All sixteen pass:

- Mean conductivity error ≤4.45e-16 m/day.
- Edge coefficient/flux errors ≤7.11e-15 m²/day and 8.89e-16 m³/day.
- Weak-form/source-matrix nodal residual errors ≤1.68e-13/7.15e-13 m³/day.
- Fixed head and anchor storage drift are zero.

Endpoint-only averaging would change coefficients by up to 2.0248 m²/day on
these patterns. Two focused native tests verify `[1,1,4]` gives mean 2 at every
vertex and neighboring triangles/cyclic ordering do not contaminate means.
A third template test checks unique incident properties. All three pass.

## Remaining gates

Native third-node arithmetic is now verified; physical state derivatives and
applied integration are not. Next is a separately registered real-Soil element
profile using lumped physical volumes, with independent operator/complete-water
Jacobian and bounded closed transient controls in the isolated candidate engine.
The source's negative coefficients, failed maximum-principle gate and material
area errors remain. No source-history/physical-validation or production promotion.

Evidence: Dropbox `Progress/24_A1_Native_Element_Probes_2026-12-20`.

The [real-Soil initial derivative profile](a1_element_applied.md) now passes
six native operator checks. Applied time integration and unsaturated third-node
derivatives remain separate; no spatial or physical promotion follows.

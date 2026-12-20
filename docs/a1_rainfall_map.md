# Registered A1 rainfall and corner-source map

The A1 load map explicitly distinguishes uniform rain on the physical flat crest
from the supplied solver's truncated-wedge corner term. Every crest face gets
`rate = intensity_m_day * unit_width * horizontal_projection`. Sloping, left,
base and right faces receive no rain. The separately labelled source corner
load goes to its unique physical owner at `(x_max,H)`; it is not redistributed
uniformly over the crest. Each load retains its physical midpoint/point support.

The contract uses the registered unit width of 1 m. Two explicit conventions
are supported:

| Convention | Geometric crest | Corner term | Total over 26 h |
|---|---:|---:|---:|
| `geometric_crest_only` | 0.288 m³/h | 0 | 7.488 m³ |
| `source_reference` | 0.288 m³/h | 0.0045 m³/h | 7.605 m³ |

The extra source term contributes 0.117 m³ over 26 h. Its magnitude is independently
checked against `I*width*(XR-x_max)/2`. The uniform crest total and spatial first
moment are checked against the actual crest endpoints, including the distinct
point-source contribution. This detects a hidden load redistribution even if
its total rate remains unchanged.

## Native verification

```sh
python3 -m validation.a1_rainfall_map \
  --registration /path/to/registration.json \
  --derivative /path/to/mesh_derivative.json \
  --output /path/to/new/rainfall-map-controls
```

Twelve native controls cover original/agglomerated meshes, three grids and both
conventions. Fits are not repeated because the prescribed load map has no material
parameter dependence. A finite source ledger feeds finite receiving ledgers through
native prescribed-flow links for four steps over 26 h. These receiving blocks
are inert mass ledgers, not Soil cells; this isolates forcing support and water
accounting from infiltration and cap switching.

All twelve pass. Per-component native rate error, global mass error and physical
support first-moment error are zero at saved precision. The largest receiving-cell
and source-inventory errors are 5.33e-15 and 1.51e-14 m³. Three focused tests verify
separate corner ownership/support, input units/conventions and rejection of
nonphysical or ambiguous owners. Both input registrations remain unchanged.

## Limits

The map preserves the source's integrated truncated-wedge load convention; it
does not claim exact equivalence to the FEM's nodal load distribution. No rain
penetration, pressure history, cap/runoff coupling or surface routing is tested.
Next are inclined one-way seepage and unsaturated crest controls, with spatial
stability still gated before a full native slope history. Production pin/app,
originals and manuscript are unchanged.

Evidence: Dropbox `Progress/20_A1_Rainfall_Source_Map_2026-12-20`.

# Source-compatible nodal registration

Offline registration now reproduces A1 source nodal rainfall, pressure-cap
ownership, initial heads and sensor interpolation on 40, 144 and 264 nodes,
for both full and split fitted variants. No transient or native solve is
performed by this registration task.

## Loads and constraints

Crest segment loads use half the horizontal segment rainfall at each endpoint.
The original truncated-wedge extra load is assigned once to the last top node.
For unit width and 30 mm/h rainfall, geometric crest rain is 0.288 m³/h,
corner extra is 0.0045 m³/h and source total is 0.2925 m³/h. These are separate
registered arrays, not a silent change of physical rainfall geometry.

Seepage caps belong to the sloping top nodes strictly left of the shoulder and
all nodes on the left truncated boundary. Crest caps belong to top nodes at
and right of the shoulder. The two sets are disjoint; seepage/crest counts are
7/5, 14/10 and 19/15 on the three grids. Seepage caps are 0 m; fitted crest caps
are 0.41349086059899126 m (full) and 0.3566916214567423 m (split). Initial heads
are -1.8272954106698314 / -1.8364959966067387 m. Sealed base/right edge ownership
is also recorded; sharing a corner with a capped top/left node does not turn
the sealed edge into a prescribed-flow boundary.

The source boundary algorithm is a **lagged active set**, whereas the isolated
native controller solves exact water-gap complementarity. Source activation
requires head to exceed its cap by 1e-3 m. Once active, seepage stays active
when `Rf <= 1e-10` in source m³/h units; crest stays active when
`Rf <= prescribed q`. Otherwise those active nodes deactivate. New activity
is used on the next step. These semantics are retained as metadata, not
claimed equivalent to the exact controller. Coupled histories must quantify
the resulting algorithmic difference.

## Sensor mapping

The original readout uses tensor-product interpolation in horizontal coordinate
and normalized terrain height, not triangle P1 interpolation. Registration
stores its four node indices, convex weights and head-to-pressure multiplier
9.81 kPa/m. It reproduces all five sensor positions; P1 is marked as having no
available source pressure observation. Head histories remain raw; no positive
pressure clipping occurs here. The earlier finite-volume LS sensor probe is a
different diagnostic and is not substituted for this source readout.

## Independent evidence

A hash-guarded original AST prefix stops after boundary/initial setup, before
the source transient loop. The original sensor loop is separately executed on
constant, x, z and non-affine synthetic nodal histories. Independently written
stdlib registration is compared with those outputs for six mesh/fit cases.

All six pass:

- Node geometry difference ≤8.89e-16 m; cap and initial-head differences 0.
- Nodal rainfall difference ≤1.12e-16 m³/day; source total error 0 m³/h.
- Exact seepage/crest ownership, unique corner owner and nonnegative rain.
- Sensor history difference ≤5.69e-14 kPa; weight-sum error ≤2.23e-16 and
  coordinate reconstruction error ≤1.78e-15 m; convex weights throughout.

Three focused tests pass, including a terrain-product field that distinguishes
the source readout, invalid/outside support and missing P1 observations.
Review corrected an explanatory active-retention metadata branch; the original
registration artifacts/code were preserved and one offline re-audit passed.
No extra source worker, native solve or parameter/tolerance changes were needed.
All 61 original delivered files and profile/reference hashes are unchanged.
Production dependency pins remain unchanged.

```sh
PYTHONNOUSERSITE=1 OPENBLAS_NUM_THREADS=1 /usr/bin/python3 \
  -m validation.a1_nodal_reference --source /path/to/original/A1 \
  --output /path/to/new/source-reference
python3 -m scripts.a1_nodal_registration \
  --registration /path/to/reviewed/registration.json \
  --reference /path/to/source-reference --output /path/to/new/nodal-registration
```

## Next gate

Predeclare bounded source-forced coupled element/controller histories using
these exact nodal loads/caps/sensor weights. Verify native source attachments,
physical ledgers, active-set switching and time refinement against an independent
reference. Explicitly separate source lagged boundaries from exact native
complementarity; do not call numerical agreement physical validation.
Source nonmonotonicity/extrema, material-area resolution, spatial refinement,
actual 26-hour histories, observations, mechanics/calibration and FS gates stay
open. The earlier N2d coupled pressure time error of 0.004754748 m is retained.

Evidence: Dropbox `Progress/31_A1_Nodal_Registration_2026-12-20`.

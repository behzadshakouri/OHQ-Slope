# Native A1 saturated pair controls

`components/a1_axis_series_diagnostic.json` and `hydrology/a1_pair.py` add an
optional two-cell diagnostic using the [A1 material](a1_material.md). It is
separate from production links, the app and the full A1 model.

## Governing control

Two sealed unit-volume cells exchange water with

$$Q=G(H_a-H_b),\qquad G=\frac{A}{d_a/K_a+d_b/K_b}.$$

The native connector selects the x or y directional conductivity, uses explicit
half-distances to a common interface and conserves the same exchange between
cells. The synthetic control uses A=1 m², d_a=d_b=0.5 m, K_y=0.24 m/day before
layer scaling and K_x/K_y=3. A second material has either the same conductivity
or a factor of 0.2. The resulting vertical conductance is 0.24 or 0.08 m²/day;
the horizontal conductance is three times as large. This series-resistance
choice is an explicit finite-volume diagnostic, not an assertion that the
external FEM's nodal/element averaging is equivalent.

All pressures remain positive, so retention theta is constant and storage
capacity C_i=V_i S_s is constant. Therefore

$$\frac{d(H_a-H_b)}{dt}=-G(C_a^{-1}+C_b^{-1})(H_a-H_b).$$

The capacity-weighted mean head is constant. The exact difference decays
exponentially. The independent variable-step backward-Euler recurrence divides
the previous difference by `1 + rate*dt_days`. These give separate references for
native discrete implementation and time-discretization error. Vertical controls
include centroid elevations +0.5/-0.5 m; horizontal controls use equal elevation.
They test total head rather than omitting gravity.

## Bounded evidence

```bash
python3 -m validation.a1_pair --output /path/to/new/pair_controls
```

The study has 16 runs: x/y axes, homogeneous/5:1 conductivity contrast and
50/100/200 steps, plus hydrostatic and reversed-gradient controls for both axes.
Each run spans one relaxation time; physical duration therefore differs by
conductance. All native files, raw observations, parameters, model/template/
binary hashes, endpoint ledger errors and fixed thresholds are retained.

The predeclared 20 December 2026 study passed all 16 runs:

- Maximum native/discrete-reference head error: 2.13e-13 m.
- Maximum global storage residual: zero at recorded precision.
- Maximum individual-cell endpoint ledger residual: 2.91e-16 m³.
- Native Darcy-flow error against the registered series conductance: zero at
  recorded precision; hydrostatic head drift below 2.23e-15 m.
- Continuous-reference head errors decrease from 0.0018242 to 0.00091589 to
  0.00045889 m; refinement ratios exceed 1.99, consistent with backward Euler.
- Reversed gradients produce signed reverse flow; heads remain within their
  initial range and all analytic saturated-domain conditions remain satisfied.

Four focused tests cover series resistance/area scaling, invalid domains,
actual interface dynamics and ledgers, gravity, reverse flow and hydrostatic
invariants. Existing material tests also pass. No broad regression suite was
repeated: production modules and the engine were unchanged.

## Remaining N2 gates

This closes **N2a**, not the full N2 task. It does not check unsaturated nonlinear
capacity, saturation crossing, a spatially refined grid, skew faces, full A1 layer
geometry or rainfall/seepage switching. The connector divides by positive endpoint
conductivities and is qualified here only for saturated axis controls; no dry
conductivity floor or unverified skew correction is introduced. Next is a bounded
unsaturated transient check against an independently converged reference, followed
by spatial/interface controls. Native full-slope comparison and calibration remain
later gates. Research evidence is in Dropbox's
`Progress/08_A1_Native_Pair_Controls_2026-12-20`.

The strictly unsaturated two-cell gate is now separately verified in
[nonlinear pair controls](a1_unsaturated.md). Spatial, saturation-transition and
skew controls remain open.

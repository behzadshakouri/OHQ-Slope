# Native A1 unsaturated pair controls

N2b extends the [saturated pair controls](a1_pair.md) to nonlinear retention and
conductivity without changing the native material or axis-series connector
JSON. The shared runner renders two sealed cells; scenario-specific checks stay
separate from the saturated analytical checks.

## Governing reference

With total water content W and unit cell volumes, conservation reduces the
reference to one unknown:

$$\dot W_a=-G(W_a,W_b)(H_a-H_b),\qquad W_b=W_{total}-W_a.$$

The independent Python reference integrates this scalar equation with explicit
RK4. It obtains pressure from the analytical unsaturated retention inverse,
re-evaluates directional conductivities and series conductance at every RK4
stage, and adds centroid elevation to obtain total head. It does not use native
flows, heads, Newton/Jacobian evaluations or observation interpolation.

The native model evolves two Storage states implicitly. Both calculations use
the same declared material/series-resistance physics; the reference is an
independent time integrator, not an independent physical model. Separately,
reference capacity is checked against finite differences of the forward
retention function, and inversion is checked by round trips.

## Execute and inspect

```bash
python3 -m validation.a1_unsaturated --output /path/to/new/unsaturated_pairs
```

The frozen study has 12 native runs: x/y axes, homogeneous/5:1 conductivity
contrast, and 50/100/200 time steps. Initial pressure heads are −0.5/−0.2 m for
x and −2/−0.5 m for y. Vertical centroids are +0.5/−0.5 m. Each run spans one
initially linearized relaxation time, calculated from initial conductance and
retention capacities. These are synthetic scale-normalized controls, **not A1
rainfall durations**: x controls span about 2.08–2.84 days; dry y controls span
about 1,416–1,418 days because of the low initial unsaturated conductivity.

RK4 uses maximum steps T/2048 and T/4096 and lands exactly at actual native
observation times. Every state must stay below −0.0001 m pressure head, retain
head bounds, and change by at least 0.01 m. Local/global ledgers, native
constitutive inversion and Darcy exchange are checked independently. Existing
outputs, inputs and failed review records are preserved.

## Verified 20 December 2026 outcome

All 12 native runs pass their predeclared criteria:

- Maximum difference between the two RK4 resolutions: 4.38e-14 m.
- Maximum finest-grid native/reference head error: 0.00015604 m; native errors
  fall by factors 1.99–2.01 as time steps halve.
- Maximum global water residual: 4.45e-16 m³; individual-cell endpoint ledger
  residual: 7.39e-12 m³ (fixed limit 1e-10 m³).
- Native water-content/pressure inversion error: 4.45e-16 m; Darcy-flow error:
  2.78e-17 m³/day.
- Minimum maximum-state-change across runs exceeds 0.093 m, so these are active
  nonlinear controls rather than unchanged-state checks.

Four new tests cover reference inversion/capacity, zero gradient and water
conservation, domain/time guards and actual nonlinear native gravity/interface
behavior. Four saturated-pair and five material tests also pass after sharing
the runner. An initial refactor regression caught a missing local time list;
that failure log was preserved and corrected before the planned study. No
material/connector equation, solver tolerance, scenario or acceptance criterion
was changed to obtain passing results.

N2 still requires spatial/interface controls, saturation crossing and skew-face
assessment. These tests establish neither full slope geometry/boundaries nor
external FEM spatial equivalence or physical validation. Detailed evidence is
in Dropbox's `Progress/09_A1_Unsaturated_Pair_2026-12-20`.

The [saturated orthogonal spatial gate](a1_spatial.md) now separately passes
with isolated implementation, temporal and spatial references. Unsaturated
spatial accuracy and saturation/skew transitions remain unqualified.

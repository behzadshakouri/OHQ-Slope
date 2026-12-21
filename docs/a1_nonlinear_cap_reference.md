# Independent nonlinear physical-water cap reference

### N3g11d1 independent nonlinear cap reference — 21 December 2026

A separate pressure-primary finite-difference Newton/active-set reference passes
original nonlinear physical-water backward Euler and cap complementarity on the
40node full-fit geometry. It uses forward W(h), mean element K and gravity;
no native Jacobian, positive affine substitution or nonlinear convexity assumption.
Equations: (X(h)-Xold)/dt+F(h)-q+E=0, h<=hcap, E>=0,
E(Xcap-X)=0. The recorded complementarity metric is
abs(min(E,(Xcap-X)/dt)) in m³/day. This clarifies the pressure-gap shorthand
in the original Plan.json; implemented gaps and acceptance were physical water.

Original negative-state spatial residual differs<=6.662e-16m³/day; global
conservation relative8.301e-17. A manufactured mixed negative/zero/positive root
passes head/water/reaction errors1.90819582e-15m/
6.9388939e-18m³/1.81243909e-14m³/day,
with the intended zero-cap node0 active. An independently solved SPD-QP positive
saturated limit agrees in head/reaction to8.29573429e-14m/
2.45141685e-11m³/day.

The50step wet control retains actual source nodal rain and original12cap owners/
values, but starts from synthetic uniform suction-0.02m. Duration
2.22090574e-05day (1.91886256s); zero cap node0 first
active at1.46579779e-05day. Final pressure range
-0.0367156736 to0.125930642m includes both
negative and positive domains. Maximum physical rate balance
1.13435572e-09m³/day, local water
5.03859454e-16m³, cumulative global water
5.9071957e-15m³. Negative reaction, cap excess and complementarity
metrics0. This verifies the selected reference roots, not uniqueness or convergence
of the nonmonotone source spatial operator.

The first invocation stopped before any nonlinear solve because a NumPy bool
could not be serialized; original code/provenance and explicit failure are saved.
A scoped JSON-only repair cast recorded criteria to Python bool. No acceptance,
material law or solver tolerance changed; the three planned solves then passed.
All61 originals, original source/profile/registration hashes and production pins
pass. Native runs0; no native switching/time-refinement/physical-validation claim.

Next N3g11d2: predeclare near-zero storage-to-head conditioning and the complete
wet-state augmented derivative/finite-radius residual probe before any native
wet-start saturation history. At exact zero the unsaturated capacity tends to0,
so the inverse water-to-head law lacks a finite left derivative; do not reuse a
positive-affine or strictly-negative classical Jacobian claim across saturation.
Retain finite-radius diagnostics and physical water/head bands. Then one bounded
native wet-start comparison against this independent nonlinear BE reference,
followed by refinement only if all gates pass. The synthetic antecedent, exact
complementarity and source lagged active set remain explicitly distinct.
Source spatial/material/full-duration/N2d0.004754748m/observations/mechanics/FS
remain open. No engine/app/pin/manuscript promotion; local commits only;
supervisor active.

Evidence in Dropbox Progress/42_A1_Nonlinear_Cap_Reference_2026-12-21: Plan.json, reference/failure.json, JSON_resolution_scope.json, Before_JSON_fix/, json_resolved/summary.json and wet_partial.json. Run scripts.a1_nonlinear_cap_reference with the registered case and a new output directory. Each failed gate stops dependent controls.

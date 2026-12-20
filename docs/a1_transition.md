# Native A1 wet/dry saturation crossings

N2d adds optional prescribed-flux and fixed-head bath diagnostics for one A1
cell. The bath keeps its head/conductivity prescribed while recording exchanged
mass; it is a boundary ledger, not an evolving soil reservoir. Existing A1
material/series-connector equations and production components are unchanged.

## References and numerical conditioning

Total water content is W=theta(h)+S_s max(h,0); its saturated retention value is
W_sat=porosity×0.92. Constant signed exchange gives the exact control

$$W(t)=W(0)+Qt/V.$$

The forced controls start/end at equal water-content distances from saturation,
so the crossing is exactly halfway through the one-day control. Negative and
positive pressure endpoints therefore need not have equal magnitude.

For coupled exchange with a prescribed bath head H_b,

$$V\dot W=Q(h)=G(h)(H_b-h),\qquad dt=V C(h)\,dh/Q(h).$$

Here C=dW/dh, and G uses the declared boundary/cell series conductivities. On
the positive-head branch C=S_s and G is constant, giving an exact exponential
solution. The negative-head travel time is integrated by composite Simpson
quadrature in a **squared head coordinate**, with 4096/8192 panels. This resolves
the near-zero behavior independently of native Newton iterations. Only W is
interpolated in time; saturated-branch evolution is analytical.

The negative-side retention capacity tends to zero at h=0, so inverse pressure
is ill-conditioned there. The frozen forced-control criterion maps an explicit
W uncertainty of ±1e-11 through the analytic inverse and checks the resulting
pressure interval. It does not silently apply the earlier static-point 1e-8 m
head tolerance to dynamic crossing roundoff or clamp the native state.

## Bounded study

```bash
python3 -m validation.a1_transition --output /path/to/new/transition_controls
```

There are 18 native runs: six prescribed wet/dry exchanges and twelve coupled
x/y wet/dry runs, each at 50/100/200 requested steps. Coupled wetting goes from
−0.1 to +0.1 m under a +0.2 m bath; drying reverses those cell endpoints under
a −0.2 m bath. Duration comes from the independent reference travel time. The
synthetic material uses the A1 laws and K_x/K_y=3. These are controlled numerical
experiments, not rainfall-case simulations.

All 18 runs pass their predeclared water/event/ledger criteria:

- Forced W error ≤2.45e-15; crossing-time fraction error ≤1.70e-13.
- Forced near-zero head error reaches 2.39e-6 m despite tiny water error; the
  declared conditioning interval reaches 6.74e-5 m width and contains native heads.
- Coupled reference-resolution W difference ≤2.95e-10 (limit 1e-9).
- Finest coupled W error ≤8.34e-6, with refinement ratios ≥1.88; finest crossing
  time error ≤0.001117 of duration (0.112%, limit 1%).
- Global mass residual ≤1.60e-14 m³; cell endpoint ledger residual ≤1.20e-13 m³.
- The finest coupled **pressure** error still reaches 0.004755 m. This is reported,
  not passed off as high-precision pressure agreement. Reference pressure
  resolution differences at those samples are <3.20e-9 m.

An audit of saved traces locates pressure errors and event lags. Event alignment
reduces some wetting error but worsens drying error; shifted traces are never
used to replace unshifted forecast scores. Application pressure accuracy must
retain/refine this time-discretization uncertainty.

Five tests check storage inversion/conditioning, exact saturated travel, axis
scaling, event interpolation/guards and actual forced/coupled native crossings.
An exact-floating-equality assertion initially failed by 1e-16; its log is
preserved, and the assertion now uses numerical equality. Native equations,
solver tolerances, scenarios and scientific acceptance thresholds were unchanged.

## Remaining work

This verifies the declared one-cell water/event transition controls, not
surface ponding/seepage switching, unsaturated spatial accuracy, skew fluxes,
full A1 geometry or physical validation. Unsaturated spatial controls are next;
near-transition pressure error must remain visible in later case refinement.
Detailed native files, frozen plan, traces, tests and pressure-conditioning
audit are in Dropbox's `Progress/11_A1_Transition_Controls_2026-12-20`.

The [unsaturated steady spatial gate](a1_steady_space.md) now passes separately.
Actual-case registration is next; transient-front/skew/boundary qualification
and the reported crossing pressure time uncertainty remain open.

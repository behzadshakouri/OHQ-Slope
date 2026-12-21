# Proposed JSON mixed pressure–water formulation

The next prototype should keep physical water as OHQ's conserved state and add
one rigid pressure coordinate per soil node. This uses existing JSON balance,
rigid, inflow and connector-probe features. It needs no engine change for the
prototype. This is a source-reviewed design; it has not been implemented or
qualified numerically.

The reason is specific: phase58's native400 run failed at step31 near saturation.
Phase59 found both a nonlocal water-coordinate finite-difference stencil and a
roundoff-sensitive water-to-head inverse. Phase60 verified that the native
finite-radius matrix is assembled faithfully: its node35 spatial column still
differs from the local analytic derivative by99.9861%. An analytic water Jacobian
alone would address the stencil but would retain the ill-conditioned inverse in
flux evaluation. A pressure coordinate lets the flux use head directly.

## Source/API findings

The assessment uses the clean isolated OpenHydroQual source
`15f2cd320ab5287f5b67e75a40d2fb90b02992a4`, without changing the production pin.
Exact file hashes and reviewed spans are recorded in Dropbox phase61
`Source_API_evidence.json`; this document does not imply an upstream API guarantee.

| Finding | Inspected implementation | Consequence |
|---|---|---|
| Ordinary water residual uses `(X-Xpast)/dt` | `aquifolium/src/System.cpp`, `GetResiduals` | Renaming ordinary Storage to pressure would conserve pressure, changing the equation. |
| A rigid Storage row omits its time derivative and starts at minus its named inflow | `System::GetResiduals`, `Block::GetInflowValue`, `Quan` JSON loader | A rigid auxiliary can impose a nonlinear retention constraint. |
| Nontransport solver reads/sets one common named state for every block | `System::GetStateVariables`, `SetStateVariables`, `OneStepSolve` | Ordinary water and rigid head blocks can share the Storage solve. |
| `.s`/`.e` select connector endpoints; `.v` averages only links possessing that quantity | `Expression.cpp`, `Block::GetAvgOverLinks` | A uniquely named zero-flow link can transmit head and water without adding physical flux. |
| Full water assembly perturbs each coordinate and reevaluates the complete residual | `System::JacobianWaterFull` | It includes the new head/soil/element dependencies; Endpoint assembly is unsuitable. |
| No direct nonlinear conserved-storage mapping is used in this residual path | `GetResiduals` and `Quan` loader | Inventing a JSON `capacity` or `conserved_quantity` key would not implement it. |
| Reviewed expression suffix parser supports self, s, e, v | `Expression.cpp` | A proposed `.p` getter for past head/water is not available in this grammar. |

The mixed formulation does not need expressions to access past values or dt;
OHQ's existing ordinary water balance already supplies the temporal term.
No source change or new nonlinear-storage kernel feature is necessary to test it.

## Equations and native representation

For node i retain `eta_i = X_i / mu`, where `mu = 1e-4 m³` and X is conserved
physical water. Add rigid coordinate `u_i = 10 + h_i / ell`, with `ell = 1 m`.
Within the existing declared head domain `-5 < h < 15 m`, u lies between5 and25;
negative physical head therefore does not require a negative native coordinate.
This is an auxiliary coordinate, not an additional physical-water inventory.

Use the unchanged forward retention/storage law:

```text
Se(h) = [1 + (alpha max(-h,0))^n]^(-m)
W_i(h) = V_i {porosity [Sres + (Smax-Sres) Se(h)] + Ss max(h,0)}
h_i = ell (u_i - 10)
```

Soil and ledger rows retain their original physical-water backward Euler balance:

```text
R_i = (eta_i - eta_i,past)/dt + [F_i(h) - q_i + E_i]/mu = 0
```

Here F is the existing conservative source-element Darcy operator including
three-node mean conductivity, layer multipliers, gravity and anisotropy.
Introduce one algebraic row per soil node:

```text
G_i = [W_i(h_i)/mu - eta_i] / tau_h = 0
```

Set the explicit row-scaling constant `tau_h = 1 day`. It gives the auxiliary
residual units1/day, matching the normalized water rows; it introduces no
relaxation ODE or physical lag. Configure the rigid auxiliary's named inflow as
`[eta_i - W_i(h_i)/mu]/tau_h`. Its native residual is minus this inflow, giving G. Its connector flow is exactly
zero. A named probe carries the auxiliary head to the soil and carries the
soil's coordinate and forward constitutive water back to the auxiliary.
Probe names must be unique among that soil node's incident links; otherwise
`.v` averaging would change the constraint or head.

The soil must evaluate **all** hydraulic constitutive fields from auxiliary head:
pressure_head, Se, theta, conductivity_x/y and positive-pressure water. Retaining
the old inverse-water Se/K path would leave part of the conditioning problem.
The forward law and parameters stay identical on the declared material domain;
its saturation floor must be preserved or shown inactive over that domain.
`physical_water = mu*Storage` remains the conserved inventory. Also expose
`constitutive_water = W(h)` and their difference for audit. VWC/theta and total
water remain distinct when compressible positive-pressure storage is present.

A proposed connector has three expression probes and `flow = 0`:

```text
aux_head       = pressure_head.e
aux_coordinate = Storage.s
aux_water      = constitutive_water.s
```

The soil's head reads `aux_head.v`; the auxiliary's inflow reads the other two
uniquely named probes. These are existing endpoint/average expressions. There
is no expression recursion through inflow: auxiliary head depends directly on
its own stored u; constitutive water depends on that head, and conserved water
on eta. Native nonlinear coupling between unknowns remains explicit.

A1's40-node model grows from54 to94 unknowns and gains40 zero-flow links. Keep
old54 indices first and append the40 head coordinates for trace comparability.
Full/refresh, FD1e-8, water stopping1e-15, existing reaction origin100, tau0.01,
geometry, rainfall, caps and physical acceptance criteria remain explicit. The
added coordinates and dense Full Jacobian may increase cost; no speed claim is
made. Existing old-profile renderers/auditors must remain immutable; the new
profile needs its own94-coordinate decoder and physical-inventory selection.

## Mathematical checks required

Let C_i=dW_i/dh and J_h=dF/dh. Ignoring the already specified cap rows for clarity,
the soil/head Newton blocks are

```text
A = [ I/dt        (ell/mu) J_h         ]
    [ -I/tau_h    (ell/(mu tau_h)) C  ]
```

Eliminating delta eta using the constraint row yields the pressure-primary
backward Euler Jacobian `(ell/mu) [C/dt + J_h]`. This elimination does not divide
by C. For a nonzero constraint residual, include its `tau_h*G/dt` contribution in
the reduced right-hand side; dropping it would change the Newton step. This is a
local algebraic equivalence, not a uniqueness or convergence proof.

The finite time term remains a **difference of conserved waters**, not
`C(h_new)*(h_new-h_old)/dt`. Replacing the former by the latter would change the
discrete conservation equation. Floating-point forward water increments still
need explicit accuracy checks; the mixed formulation does not promise arbitrary
precision or remove every near-zero branch issue.

Zero-flow head probes add no physical transfer. Audit physical inventory using
only40 conserved soil waters and the two ledgers; exclude40 rigid head
coordinates and12 reaction coordinates. Existing reaction-closure residuals
must still be included in local/global ledger checks. Do not sum all94 Storage
coordinates as water or treat the auxiliary inflow as an external water source.

Retain the existing water-cap reaction complementarity and independently check
raw head limits and water/constitutive consistency. At exact zero head or a min
tie, use declared directional/finite-radius controls, not a claimed classical
inverse derivative. Direct head initialization, forward-water initialization,
rigid constraints, cache invalidation and rollback must all agree.

## Options considered

| Option | Assessment |
|---|---|
| Analytic/adaptive water Jacobian | Could improve the derivative stencil; retains inverse-water rounding in fluxes. Not sufficient evidence to retry400 blindly. |
| Replace ordinary Storage by head in JSON | Rejected: the existing residual would time-differentiate head. |
| Rigid JSON head plus conserved-water blocks | Selected for a bounded prototype: preserves OHQ's water balance and uses available coupling APIs. Adds40 algebraic unknowns. |
| New generic nonlinear-storage engine mapping | Possible later optimization, requiring explicit native API, transport/limiter/rollback/Jacobian audits and compatibility tests. Not needed for the first prototype. |
| Smooth the retention curve or relax thresholds | Not selected; these would change the physical model or accepted accuracy and are outside this numerical-coordinate proposal. |

## Bounded implementation gates

1. First save a separate scope for JSON generation and **one static six-unknown
   probe**: three isolated water/head pairs at h=-0.02 m, the cached critical
   -2.7512395104733355e-6 m, and +3.66840676488277e-5 m. No transient solve.
   Verify exactly one matching probe per endpoint, zero physical connector flow,
   positive/nonlimited coordinates, consistent forward water, Se/K/head, rigid
   rows and full finite-radius matrix samples. Use existing static residual
   1e-8 m³/day and matrix2e-7 relative, spatial-block2e-6 relative and auxiliary-block1e-5 absolute
   gates, restoration1e-14 and inherited
   water/head/K consistency bands. Report the constraint's physical-water error
   separately as `mu*tau_h*abs(G)`, requiring both <=1e-14 m³ and <=1e-11
   volumetric. Report direct-head initialization error and use its declared
   1e-10 m static gate; this does not invert conserved water. Keep original
   parameters; no point-head inversion requirement for this direct-head profile.
2. Only after that passes, predeclare a conservative coupled two-cell BE control
   with independent pressure-primary reference, including a critical negative
   head and a cell away from zero. A sealed scalar water target alone cannot
   demonstrate well-resolved near-zero head, since the forward law is also flat.
   Check physical local/global ledgers, constitutive consistency, actual Newton
   exits and refinement. Declare crossing/active-zero/release cases separately.
3. Only then predeclare a full94-unknown static critical-state matrix/control.
   Preserve Full dependencies, native sample equivalence and exact inventory
   selection before any transient application case.
4. Only then predeclare a precise-reference-seeded step30-to31 BE control.
   The failed58 raw history is missing, so this would be a consistent reference-
   seeded control, **not** an exact replay of a saved failed native state.
5. Only after all component gates pass, plan a new homogeneous mixed-profile
   native200/400/800 study against retained precise references. Old native55
   cannot serve as its homogeneous200 member because its coordinates differ.
   Do not launch these histories automatically from this design assessment.

The assessment does not qualify native400/800, source-initial/full-duration A1,
spatial convergence, N2d pressure time uncertainty, a second calibration fit,
experimental validation, mechanics or FS uncertainty. Manuscripts, production
app/engine pins and prior successful/failed evidence remain unchanged.

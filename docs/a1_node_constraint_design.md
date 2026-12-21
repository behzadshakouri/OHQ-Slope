# Candidate nodal water-cap reaction constraint

The source element model applies pressure caps at boundary nodes. A proposed
JSON construction uses a physical Soil node, an algebraic reaction controller
and a physical excess-water collector. Native feasibility remains unverified.

Let `X` be physical nodal water, `Xcap=V*W(hcap)`, `E` the outward reaction
(m³/day) and `tau>0` a fixed numerical scaling time. Define

`phi = min(E, (Xcap-X)/tau)`.

The equation `phi=0` imposes `E>=0`, `X<=Xcap`, and complementary activity.
Monotonicity of the constitutive law makes the water cap equivalent to a head
cap. Water coordinates avoid subtracting an ill-conditioned near-saturation
pressure inverse inside the constraint; its reported head uncertainty remains.

A Soil→controller link transfers `E`. A controller→collector link transfers
`E+phi`. The controller's rigid balance gives `(E+phi)-E=phi=0`. Accepted states
then close physical Soil/collector mass, including a finite rain ledger.
`E` is an algebraic flux unknown, represented by the engine's rigid balance
variable with explicit flux units; it is excluded from physical water inventory.
The controller reads Soil water through a unique incident-link property.

A first bounded benchmark should use a positive-pressure cap and prescribed
rain, where independent implicit steps satisfy
`Xnew=min(Xold+dt*R,Xcap)` and
`Enew=(Xold+dt*R-Xnew)/dt`.
Only after passing activation, release, physical ledgers and Full derivative
checks should the zero-pressure seepage cap and conditioning band be tested.

Required native gates include reaction sign, constraint residual, absence of
unintended availability-factor reinterpretation, exact physical mass accounting,
old source/pin preservation and independent time/reference checks. The engine's
negative-storage handling must be inspected and exercised because the rigid
unknown represents flux. No controller or full-case boundary qualification is
claimed from this design. Scaling tau must be frozen and numerically assessed,
rather than fitted to observations.

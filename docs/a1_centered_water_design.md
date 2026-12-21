# Proposed centered-water JSON control — unverified

Latest: [centered-water controls](a1_centered_cap.md) now pass the original
global reaction gate in the positive benchmark. The earlier design and failed
variants below are preserved; unsaturated/source qualification remains open.

For the next positive saturated benchmark, use one common mu=1e-4m³ and
`eta_i=1+(X_i-X0_i)/mu`. Native balance flows are `Q/mu` for every physical node,
Rain and Collector. Physical inventory is `X0_i+mu*(eta_i-1)`; the rigid reaction
coordinate is excluded. Uniform mu is essential for connector cancellation.
A per-node scale cannot share one conservative connector flow unchanged.

For initial total head H0=10m and C_i=V_i*Ss, the equivalent positive-branch law is
`H_i=H0+mu*(eta_i-1)/C_i`. Conductivities remain the same fitted saturated values.
Cap coordinate is `eta_cap=1+C_i*0.001/mu`; physical water gap is
`mu*(eta_cap-eta_i)`, avoiding subtraction of large physical inventories.
Reaction is still `E=qscale*(u-1)` and phi=min(E,gap/tau); Soil→controller and
controller→collector balance flows are `E/mu` and `(E+phi)/mu`. Keep physical
flow observations separately in m³/day. Algebraic zero sets and physical
governing equations are unchanged; the finite representation differs explicitly.

Before implementing, save a finite plan: two scalar activation/release controls,
one54unknown active Full matrix and at most one full200 pilot. Preserve all old
models. Require exact physical flux laws, constitutive physical-water agreement,
physical mass ledgers, positive accepted coordinates/physical stocks and no
availability reinterpretation; retain all original head/reaction/condition gates.
With eta near1, one coordinate ULP maps to about2.22e-20m³, reducing the200step
update accumulation relative to unscaled O(0.1–1)m³ inventories. This is a
prediction requiring native evidence, not a verified error bound.

Do not modify production Soil or engine pins. Use isolated custom JSON clones
and an explicit renderer/audit hook. Reuse the existing geometry, fitted operator,
reference caches and raw failed cases. The proposal is only for a bounded,
positive-pressure window; it does not establish physical emptying/limiter behavior
or generic unsaturated correctness. Stop on a failed scalar or matrix gate.

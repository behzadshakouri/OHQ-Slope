# Coupled-cap refinement: retained controls and unresolved finest-step gate

Latest: [FD-resolved roundoff assessment](a1_cap_roundoff.md) shows that the
rate discrepancy persists with zero cap residual; accumulated state-update
roundoff, rather than residual scaling alone, explains the worst point.

The full100 history passes all original gates and the prior full50 was retained
without a native rerun. The activation/refinement task remains open. Full200
with the original10m³ auxiliary inventories fails to converge; a smaller-ledger
full200 completes but fails the strict reaction comparison. Neither is marked
qualified. Split50/100/200 were not launched after the first failure.

## Reuse and new evidence

A reusable cache loader verifies the exact saved hash, initial state, times,
current stiffness/forcing, stationarity, primal/dual feasibility, non-cap
reactions and complementarity before reconstructing a reference object. Existing
full2048/4096 histories are reused; no reference integration was repeated.
Current-model stationarity maxima are1.43e-12/2.80e-12m³/day, with zero bound,
dual, non-cap and complementarity violations. A focused test rejects a cache
under altered forcing or hash. The old full50 model/template/initial/cap inputs,
raw/result/binary hashes and archived audit profile were verified; no duplicate
trajectory or audit was performed. One renderer regression and exact default
input comparisons also pass.

Full100 passes head and reaction errors versus same-step QP, including reaction
error7.880e-9m³/day under the unchanged1e-8 gate. Its raw outputs and all prior
full50 evidence remain reusable.

## Finest-step failures are preserved

The original full200 first exhausts Newton iterations with the10m³ Rain bath
as maximum residual location (about4.93e-7m³/day); timestep reductions then
lead to Jacobian condition rejection. At its requested dt, one inventory ULP
corresponds to about1.14e-6m³/day. This identifies an auxiliary-ledger precision
problem preceding the rank failures; a passing static Jacobian alone did not
qualify the nonlinear history.

An explicit custom JSON ledger uses initial physical stock
`2*sum(abs(q))*duration` =4.3846153846153765e-6m³ in Rain and Collector.
The original10m³ default and existing JSON component are unchanged. This
changes auxiliary inventories, not prescribed Soil forcing, material laws or
cap roots. The smaller-ledger full200 completes exactly200steps; minimum ledger
stock is2.1923e-6m³ and prescribed rain is not availability-limited.

All original single-case gates pass **except reaction agreement**:

- Head versus discrete QP9.016e-13m; reaction error6.819e-8m³/day exceeds1e-8.
- Physical global/local mass errors1.918e-15/9.132e-16m³.
- Constraint residual5.993e-11m³/day; cap violation0; constant-K/controller-head
  errors0; fine-reference head error3.902e-7m.

For active nodes, water gap=tau*constraint residual. With tau/dt1000,
rate errors can amplify the small cap residual by that factor. This explains
why excellent head/conservation agreement does not establish reaction accuracy.
The original gate remains failed; it was not loosened.

A further scoped tau100dt static test lowers condition to9.54e12 but fails the
Full/analytical derivative gate (0.003085 relative): the default central water
probe crosses the min branch at the selected E0.01m³/day witness. The native
trajectory was mistakenly started by a later tool call after the diagnostic
returned nonzero, then immediately stopped (exit130). Incomplete artifacts are
preserved and unqualified. The research driver now enforces the preflight
passed/condition checks inside Python before creating output or launching OHQ.

## Concrete next gate

Before another history, save a bounded derivative-resolution control:
tau100dt, the same active witness, relative water-Jacobian step1e-8 rather
than1e-7. The smaller probe should stay inside the differentiable branch; this
must pass the unchanged2e-7 derivative tolerance and1e14 condition gate.
Only then consider one200step smaller-ledger native pilot with that explicit
FD setting and all original reaction/conservation/head tolerances. Preserve
all failed variants. Do not rerun qualified full50/full100 or cached references.
Three split cases, coupled release, source zero-cap/saturation and long actual
histories remain pending. Spatial/material/extrema/physical/mechanics/FS gates
and N2d pressure time error0.004754748m remain open. No production engine/app
pin, solver threshold or manuscript changes.

Evidence: Dropbox `Progress/34_A1_Coupled_Activation_Refinement_2026-12-20`.

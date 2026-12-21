# Centered spatial release controls

Latest: [generic nonlinear scaled-water components](a1_scaled_water.md) now
pass law/emptying/isolated zero-cap gates. Generic spatial/source gates remain open.

Six spatially coupled positive-branch release restarts pass both fitted variants
at50/100/200steps. This extends the scalar release check; it is a synthetic
withdrawal control rather than an actual rainfall or experimental history.
The original head/reaction/mass/time acceptance limits remain unchanged.

## Initial state and forcing

Each fit starts from its retained qualified200step activation discrete-reference
head state. It is not a newly supplied observation or a missing GeoStudio final
history. Soil head/water continuity against the retained native state is checked
before launch. Reference initial conditions are explicit and shared by native
and independent QP. The activation terminal state remains a discrete seed with
its previously measured time uncertainty; restarting does not erase that error.

Only the registered nodal forcing signs are reversed. This is prescribed
withdrawal with the same spatial weights and magnitude, not negative physical
rainfall. Artificial Rain/Collector ledgers are reinitialized for this restart;
continuity refers to Soil water/head. Their positive stocks and physical mass
ledgers are verified independently during each run.

At initially capped nodes, qnew-SH is negative, so the algebraic right-limit
reaction is0. Reaction may jump when forcing changes; water/head remain
continuous. Reaction flux scale is explicitly0.1m³/day, replacing activation's
0.01 solely as a numerical coordinate. The predicted tied Newton coordinate
stays above0.827, avoiding a spurious negative generic Storage coordinate.
Physical root equations are unchanged. Native accepted coordinates and actual
physical fluxes must still pass all checks.

## Independent matrix and history checks

Two native54unknown/12rigid initial matrices are verified before either fit's
histories. At exact min ties, the independent central generalized derivative
has half gap/half E terms; this is not claimed to be a unique classical
Jacobian at a nonsmooth point. Inactive rows retain the E derivative.

Matrix relative errors≤2.2518934e-10; infinity condition≤1294878.3
under the unchanged1e14 gate. Soil seed head/water discrepancies are
≤5.3290705e-15m/1.110223e-16m³.

Independent constrained BE histories use the retained initial state and signed
forcing, plus nested2048/4096 reference panels. Physical native inventories
exclude rigid reaction coordinates and include finite auxiliary ledgers.
Every node/bath has an actual-flow ledger; physical flow and coordinate scaling
are checked. Effective Full/refresh/FD1e-8 and exact requested steps pass.

Across six histories:

- Global discrete head/reaction errors≤1.1255879e-14m /
  0m³/day.
- Physical global/local mass errors≤3.4120469e-15 /
  5.5523555e-17m³.
- Flow-law error≤2.220446e-16m³/day; cap residual,
  cap violation, negative reaction, controller-head and constant-K errors0.
- Reference resolution≤5.1738921e-08m;
  time-refinement ratios2.021361–2.050341.
- Finest fine-BE head errors1.008e-6m(full)/5.389e-7m(split).
- Minimum accepted physical coordinate0.99459358; constitutive physical
  water checks pass1e-13m³.

Both initially capped nodes recede by at least the predeclared1e-4m; accepted
outward reaction is0 throughout, as expected after this withdrawal reversal.
One renderer regression and three exact legacy input comparisons pass without
repeating prior native runs. All61 delivered files, source/object/profile and
seed hashes are unchanged. No activation history was rerun.

## Next scientific gate

Predeclare a generic nonlinear retention/storage JSON profile for actual source
initial suction and zero-pressure seepage caps. The positive affine head law
used here must not be applied to unsaturated source states. Require physically
faithful coordinate/emptying behavior, component and zero-cap crossing checks,
then complete negative-domain element derivatives before any source saturation
history. Near saturation retain the declared water-to-head conditioning bands.

Source lagged-active-set versus exact-cap semantics, spatial nonmonotonicity/
extrema/material-area/refinement, observations, mechanics/calibration/FS and
N2d pressure-time error0.004754748m remain open. No source long-history, physical
validation, production engine/app/pin or manuscript promotion is implied.

Evidence: Dropbox `Progress/38_A1_Coupled_Cap_Release_2026-12-21`.

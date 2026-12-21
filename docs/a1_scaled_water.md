# Generic nonlinear scaled-water component controls

A separate custom JSON profile now preserves the original nonlinear A1
retention/head/conductivity laws while scaling the balance coordinate. It does
not reuse the positive affine head approximation. Twelve sealed material points,
one finite-ledger emptying control and eight zero-pressure cap activation/release
controls pass. Spatial derivatives and actual source saturation histories remain
unqualified.

## Physical coordinate and emptying

Native eta=X/mu, with common mu=1e-4m³; physical_water=mu*eta. Each physical
connector balance flow isQ/mu, with separate physical-flow observations in
m³/day. Physical empty X=0 is exactly eta=0, so the native availability bound
represents the same physical empty stock. The controller uses cap_coordinate
=Xcap/mu, physical gapmu*(cap_coordinate-eta), reaction scale0.1m³/day and
tau100requested_dt. Rigid reaction coordinates remain excluded from inventory.

The original water_content/head/Se/theta/K expressions are cloned unchanged
except that water_content reads physical_water/bulk_volume. Production material
JSON and engine pins are unchanged. Soil drying below the original retention
numerical domain is not claimed: emptying is tested on finite accounting ledgers,
not by evaluating the Soil inverse retention law at zero water.

## Actual evidence

One sealed native batch covers both fitted materials, volumes1m³ and minimum
source coarse-node volume0.010118343195266279m³, and heads-1.8,-0.1,+0.1m.
Maximum head error1.102e-14m, water-content error5.552e-17, Se4.441e-16,
conductivity error5.996e-15m/day and physical-water error1.388e-17m³ pass their
original component tolerances. These sealed points prove law/units, not dynamics.

The finite source starts2.1e-4m³ and sink2e-4m³. Prescribed0.01m³/day continues
for0.04day; physical depletion at0.021day falls inside step53. The accepted
outflow correctly takes a partial interval, then stops at empty source. Exactly
100steps complete, without negative physical stock. Water-reference/global/local
errors≤3.253e-19/8.132e-20/2.711e-19m³; accepted flow error≤1.605e-16m³/day.
This directly verifies limiter scaling rather than inferring it from units.

Eight100step zero-cap histories cover both materials, both volumes and wetting
fromh=-0.1m or withdrawal fromh=0. Exact independent continuous and implicit
water histories and interval-compatible reactions are used. Maximum errors:

- Volumetric water 4.2860858e-15, under1e-11.
- Reaction 2.7739963e-13m³/day; constraint
  1.4228603e-15m³/day.
- Physical global/local water 1.831868e-15/
  1.8279649e-15m³; flow law6.4125079e-19m³/day.
- Cap violation8.3266727e-16m³; negative reaction0.

Near saturation the established reference volumetric-water±1e-11 interval is
mapped through inverse retention to head and conductivity bands. Every raw
saved head/K satisfies those bands. Raw point errors are retained: maximum
head2.472e-6m and K1.419e-9m/day; maximum head-band width7.000e-5m. These point
errors are not silently scored with the positive-pressure head tolerance or
represented as exact saturation values. Sealed-point tolerances remain unchanged.

All cases verify actual Full/refresh/FD1e-8 and synchronized finite complete
outputs. Native initial placeholders are replaced only in audit arrays with
declared states; original raw files are preserved. Source/profile/object hashes
and all61 original delivered files pass; no positive control was rerun.

## Next gate

Predeclare negative-domain source-element Full derivatives for this generic
coordinate/profile, including third-vertex conductivity and complete nodal
boundary/control dependencies. Uniform scaling cancels analytically in the
spatial Jacobian, but native implementation evidence is still required. Then
bounded actual-source pre-saturation histories can reuse the earlier independent
physical-water references, before any coupled zero-cap saturation history.

Source lagged-active-set/exact-cap differences, spatial nonmonotonicity/extrema,
material-area/refinement, physical observations, mechanics/calibration/FS and
N2d pressure-time error0.004754748m remain open. No actual rainfall experiment,
source long-history or physical/production qualification follows from these
component controls.

Evidence: Dropbox `Progress/39_A1_Generic_Scaled_Water_2026-12-21`.

# Native400 conditioning diagnosis

### N3g11h offline conditioning diagnosis — complete, 21 December 2026

Four cached precise400 states29–32 were examined without any new native or
reference integration. Independent pressure Jacobians agree with branch-preserving
five-point differences to at most9.015e-9 relative (predeclared limit1e-5).
Analytic and current-radius augmented matrices conserve columns to at most
2.108e-16 and2.243e-13 relative (limit1e-9). Temporal storage, all54 unknowns,
controller partials and physical-volume capacities are included. These checks
qualify the diagnostic arithmetic, not native400 accuracy or failure causality.

At node35, the reference head approaches zero from below: state30=-1.227909e-4 m;
state31=-2.751240e-6 m, before positive state32=3.668407e-5 m. At encoded state31,
the distance to saturated water is only1.776357e-13 in eta, while the existing
relative1e-8 stencil has radius4.119527e-7. The stencil spans heads-6.172769e-4 to
+4.071343e-6 m. Its spatial column differs from the local analytic derivative by
99.9861%; errors at29/30 are71.4665%/91.2311%, falling to5.125e-9 relative in the
positive32 control. Thus the fixed finite radius is strongly nonlocal across the
storage branch near the failed step; reducing the Newton stopping threshold
alone does not address this derivative discrepancy.

A separate floating-point effect is visible at encoded state31: the independent
water inverse gives-2.772081e-6 m instead of the precise reference-2.751240e-6 m.
The reconstructed physical soil BE residual reaches1.735429e-6 m³/day. Moving
eta35 up by one representable value jumps decoded head to-2.725796e-6 m and
changes the residual by3.854071e-6 m³/day; moving down leaves the decoded head
unchanged. The analytic BE condition number rises from1.014e7 at30 to6.371e9 at31,
then drops to2.837e4 at32. This is evidence of water-to-head conditioning and
roundoff near saturation; it is **not** a global lower bound on attainable error.
Other coupled states may respond, and the missing failed native states cannot be
reconstructed. No FD sweep, optimization, tolerance relaxation or root solve ran.

The exact native first-failure reason remains the logged iteration-limit
rejection at step31 (101 logged iterations, followed by dt reduction to0.2).
This offline reconstruction uses the established independent material/element
law at rounded cached reference coordinates, not an actual engine matrix or
failed native iterate. All61 originals, source/object/binary/profile/cache/
registration hashes and production pins pass; failed58 artifacts and earlier
qualifications remain unchanged. Native400/800 and physical validation remain
unqualified. No manuscript or production change, message or push occurred.

Next N3g11h-native-probe: predeclare exactly one static native54-state probe at
cached precise400 state31, using the same isolated15f2cd3 engine objects and
relative1e-8. Reuse the established C++ full-matrix/sample harness; capture actual
state, head, finite radii, native residual samples and restoration. Compare with
the independent finite-radius/analytic diagnostics using existing static gates,
record raw point head plus inherited water-based head/K bands, and stop on the
first mismatch. This requires no transient or full400/800 retry. Only after
native evidence resolves arithmetic versus conditioning should a separately
bounded numerical-coordinate/Jacobian proposal be considered. Source-initial/
full-duration/boundary/spatial/N2d/second-fit/observations/mechanics/FS gates stay
open; supervisor active.

Reproduction: scripts.a1_wet_conditioning_audit; saved scope and complete matrices in Dropbox Progress/59_A1_Native400_Conditioning_Diagnosis_2026-12-21/{Plan.json,offline/}. Every state contains pressure_analytic/pressure_fivepoint and full BE_analytic/BE_current_radius matrices. Linearized corrections are diagnostics only and were not applied as new roots.

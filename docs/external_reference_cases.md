# External reference case intake

See the [working wrappers and comparison CLI](reference_backends.md) and
[supervised integration plan](plans/reference_integration.md).

The 20 December 2026 delivery adds two standalone Python finite-element
reference models. They are not OHQ plugins or native OHQ validation results.
Research originals, numerical replays and detailed audits remain in the private
Dropbox research workspace under `Milad_delivery_2026-12-20`; no supplied source,
paper asset or experimental dataset is redistributed here.

| Reference | Verified in intake | Remaining gate |
|---|---|---|
| Xu A1 rainfall-only centrifuge case | Numerical pressure/FS replay agrees with shipped histories to numerical precision; scores recomputed independently | Same-event temporal holdout passes the adopted pressure criterion at only one of four sensors; independent event validation and native OHQ mapping remain open |
| GeoStudio RUN_01 calibration | Supplied logs reproduce the final THS=1, KS=1.3, MW=0.001 selection; mesh and earlier pressure CSV checked | Core solver modules/reference inputs and final selected pressure/FS histories are missing, preventing full replay |

The GeoStudio pressure CSV supplied with the package matches the earlier
THS=0.55 / KS=1.4 calibration. It must not be labeled as the final selected run.
KS in that package multiplies a conductivity function; it is not the A1
conductivity in metres per hour. Source-project identity must be confirmed
before associating RUN_01 with an existing case.

The A1 replay completed numerical solves, statistics and figures. Its final
author workbook/CSV export stage was not reproduced in the compatible isolated
environment because pandas was unavailable. The supplied workbook was checked
separately against its CSV histories.

## Requirements before native OHQ comparison

1. Register each case separately with source versions, physical geometry,
   coordinate/time units, rainfall support, initial conditions and all boundary
   functions. Preserve the original case names alongside internal identifiers.
2. Translate retention and conductivity equations, saturation limits, storage,
   anisotropy and monitoring operators explicitly. Parameter names alone do not
   establish equivalent constitutive laws.
3. Audit prescribed rainfall geometry and actual accepted boundary flows. The A1
   truncated-mesh potential rain vector is about 1.5% below its ideal full crest
   amount; this is distinct from a numerical mass residual.
4. Keep raw pressures and declare comparison transformations. A1 clips modeled
   sensor pressures to zero and derives its FS baseline from the target curve.
   Its missing P1 contribution is set to zero with the two-point divisor retained.
   These are observation/mechanical assumptions requiring explicit review.
5. Establish space/time sensitivity and independent scenario tests before
   describing physical validation or calibrated prediction intervals. Confidence
   intervals on an error metric do not establish predictive interval coverage.

These references do not close the existing native OHQ near-saturation or spatial
accuracy gates. The completed fixed-unit-weight C01 mechanical control retains
its status; Liu experimental forcing and source-parent questions remain separate.
The intake changes no production engine pin, app behavior or manuscript claim.

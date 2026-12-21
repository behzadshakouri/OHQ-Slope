# Wet-start finite-radius stopping attribution

### N3g11e stopping/conditioning diagnostic — 21 December 2026

Three preserved failed-history states (steps4,31,33) pass an offline consistency
study; no native jobs, reference histories, source/configuration or tolerance
changes. Physical-pressure tangents at1e-6/1e-7 agree and predict the retained
BE state-error correction to <=4.602e-14m. At step33 the predicted reaction
correction differs from actual BE-vs-native error by1.578e-11m³/day.

At first failed step4, native physical BE defect9.896e-6m³/day requires a true
local water correction2.262e-10 relative to stored water, above the native
small-update scale1e-10. Reconstructing the54unknown current-state native-style
FD1e-6 matrix instead predicts max relative update6.003e-11; global update
2.371e-14. Every block would satisfy the reconstructed balance-or-small-update
exit rule. The finite-radius secant crosses the inverse-law saturation switch
near the newly positive free node; it can understate the needed Newton update.
This identifies a credible numerical mechanism without changing physical laws.
It is a reconstructed next correction, not a recorded final native matrix/dx.

At step31 local defect1.016e-5m³/day coexists with history forcing9.979e-6m³/day;
reconstructed FD max relative update2.887e-11. At step33 local defect is only
2.168e-10m³/day, but prior-state error supplies9.794e-6m³/day history forcing.
Local reaction correction7.117e-12m³/day versus history-aware target correction
-6.117609e-7m³/day explains the delayed reaction mismatch. Both pressure-tangent
radii and linear-system residual gates pass. Actual per-column FD scales are
proven dominated by current/past state, with throughput included explicitly.

N3g11e remains unqualified; failed46data/gates are unchanged. All61originals,
source/profile/retained/registration hashes and production pins pass. This is
failure attribution, not native-history, physical-validation or uniqueness proof.

Next N3g11e-remedy: scope a JSON-only numerical profile with smaller soil FD
radius and a shifted positive rigid reaction-coordinate origin, so the controller
FD signal remains resolved against constant rainfall residuals. For example,
FD1e-8 with u0=100 preserves E=0.1*(u-u0), original complementarity zero sets and
physical eta=X/mu emptying. Treat that example as an unqualified candidate:
check rigid small-update scale0.1*u0*1e-10 against reaction acceptance1e-8,
then original emptying/zero-cap law support and wet-initial/activezero full
residual/radius/boundary gates before any one-history retry. Reuse existing
objects/harness, keep physical acceptance thresholds, and stop on a failed gate.
No isolated or production engine change is needed to test this JSON hypothesis.
Spatial/material/full-duration/N2d0.004754748m/observations/mechanics/FS remain
open. No app/pin/manuscript promotion or push; supervisor active.

Evidence in Dropbox Progress/47_A1_Wet_Stop_Diagnostic_2026-12-21: Plan.json, offline/provenance.json and summary.json, three step directories containing pressure-tangent corrections, physical local/target/history residuals and full reconstructed FD matrices. Run scripts.a1_wet_stop_diagnostic against the exact failed46/native and retained42/json_resolved directories.

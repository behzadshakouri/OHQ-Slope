# Generic nonlinear source-element derivative qualification

### N3g11b generic nonlinear element derivatives — 21 December 2026

Four initial54unknown/12rigid Full matrices pass on40source nodes, bothfits,
at fitted initial suction and -0.1m. The nonlinear eta=X/mu JSON keeps gravity,
third-node conductivity derivatives, original nodal rainfall and12inactive caps.
Analytic/five-point relative error<=5.885e-12; column conservation<=3.172e-16.
Native soil-spatial relative error<=2.280e-9 and boundary absolute error
<=2.305e-7, within unchanged2e-6/1e-5 gates. Global matrix relative<=1.991e-9.
Initial dimensionless eta error<=9.095e-13, head<=1.777e-15m; restore error0.
The harness legacy field initial_storage_error_m3 reports eta here, not m³.
Endpoint spatial errors1.889–2.113% fail; Full remains required.

Two failed variants are preserved. FD1e-8 caused boundary subtractive cancellation
(2.474e-5>1e-5). A scoped FD1e-6 retry passed source but wet static dt0.1day
inflated throughput-scaled perturbations, giving7.098e-6 soil error. The saved
wet resolution uses static dt1e-4day with FD1e-6, keeping every tolerance and
physical equation unchanged. No time integration occurred. One exactly matched
full-source result was retained; only three additional matrices were probed.
All61 originals, source/objects/profile/registration/harness hashes and production
pins pass. This qualifies initial negative-domain derivatives only.

Next N3g11c: bounded actual-source pre-saturation full/split histories with generic
nonlinear storage, retained independently integrated physical-water references,
explicit reference-cache identity and mass/step/Full/refresh checks. Then coupled
zero-cap saturation, distinguishing exact complementarity from the source lagged
active set. No forward, saturation or physical-validation qualification follows
from these initial matrices. Source spatial nonmonotonicity/material geometry,
N2d0.004754748m pressure-time, observations, mechanics and FS gates remain open.
No engine/app/pin/manuscript promotion; local commits only; supervisor active.

Evidence remains in Dropbox Progress/40_A1_Generic_Element_Derivatives_2026-12-21: Plan.json, Resolution_scope.json, Wet_dt_scope.json, native/ and resolved/ failures, and domain_resolved/ four-case summary. Reproduce with scripts.a1_scaled_element_derivatives using --relative-step 1e-6 --wet-dt .0001; the default settings retain the failed original experiment. No forward-solver claim.

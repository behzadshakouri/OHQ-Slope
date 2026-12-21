# Generic nonlinear source pre-saturation histories

### N3g11c generic source pre-saturation histories — 21 December 2026

Two generic nonlinear source histories pass, full/split40nodes and200steps,
with actual nodal rain and12inactive cap controllers. Original VG/head/K law,
eta=X/1e-4 and physical flowsQ/mu; both auxiliary physical stocks10m³.
Full/refresh/FD1e-6 verified; each400Jacobian assemblies. No new reference-grid
integration: retained2048/4096panel physical-water RK4 caches passed original
producer-profile/equation/registration/shape/initial/mass and unchanged-hash gates.
The original renderer and reference equations are AST-identical; two optional
trial hooks preserve default physical-coordinate behavior.

Maximum fine-reference pressure error5.66526803e-09m;
coarse/fine reference difference2.46336285e-12m.
Generic vs retained physical-coordinate200step pressure/water errors
1.6009416e-13m/5.38458167e-15m³.
Physical native global/local mass errors2.13162821e-14/
2.06277595e-14m³; flow-law error3.19839641e-18m³/day.
Reaction/constraint error0; minimum cap margin
1.82729483m.
Durations only0.0870322079–
0.100537723minutes; pressure activity
0.0293692547–
0.0293726939m. This is a bounded
pre-saturation coordinate-equivalence check, not the26hour rainfall experiment.
All inherited tolerances unchanged. Native raw histories are finite/synchronized
with exactly200steps and requested end time; retained legacy logger strict-end
NO flag is recorded separately in Execution_review.json. All61 original files,
source/object/profile/cache/output/registration/binary hashes and production pins pass.

Next N3g11d: predeclare an independent nonlinear coupled backward-Euler water/
cap reference and verify its balance/complementarity/constitutive equations before
native actual-source zero-cap saturation. Bound one case and stop on a failed
reference/derivative gate. Exact complementarity and source lagged-active-set
switching remain distinct. No generic time order was newly established here;
source spatial nonmonotonicity/material geometry, full-duration histories,
N2d0.004754748m pressure-time, observations, mechanics and FS gates remain open.
No engine/app/pin/manuscript promotion; local commits only; supervisor active.

Evidence in Dropbox Progress/41_A1_Generic_Source_Histories_2026-12-21: Plan.json, native/provenance.json, native/summary.json and Execution_review.json. The driver scripts.a1_scaled_source requires the retained phase32 cache/producer baseline and phase40 derivative prerequisite. It stops on a failed first history. No new generic refinement suite or source-saturation claim.

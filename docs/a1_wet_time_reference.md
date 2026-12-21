# Nonlinear wet-start reference time refinement

### N3g11f nonlinear reference temporal controls — 21 December 2026

Independent nonlinear physical-pressure BE100/200 histories pass all functional,
water-balance, complementarity and activation-bracket gates on the same full-fit
40node synthetic wet-start case. Exactly300new reference steps, retained42BE50
unchanged, native jobs0. Original material, source rainfall/caps, T and reference
internal stop/acceptance tolerances remain unchanged; no finer reference grids.

Maximum rate residual1.925e-9m³/day, local water4.274e-16m³ and cumulative
global water4.248e-15m³; negative reaction, cap excess and complementarity0.
Mixed positive/negative domains persist; at most8Newton iterations. First active
zero-cap times1.443589e-5/1.421380e-5day (100/200) remain within original50dt
of retained50activation1.465798e-5day.

Common-grid volumetric-water differences50–100=3.321896e-6 and
100–200=2.067752e-6; observed ratio1.606525 passes the predeclared1.6gate,
with little margin. This is observed self-convergence, not an asymptotic proof.
Head differences2.206547mm/1.683108mm give ratio1.310996. The provisional finest
1mm intergrid pressure criterion FAILS and remains open. The nonlinear inverse
nearzero reduces head regularity; no first-order pressure convergence is claimed.
Worst water changes occur at node35/t=4.441811e-7day, and worst refined head
change at node35/t=6.662717e-7day, during early saturation crossing.

These accepted per-grid references support matched native100/200 comparisons;
they do not establish complete temporal or continuous-pressure accuracy. All61
original files, source/profile/retained/registration hashes and production pins
pass. N2d0.004754748m remains a separate unresolved pressure-time gate.

Next N3g11f-native: predeclare exactly two matched full-fit native100/200 histories
using qualified u0100/FD1e-8 and these cached references, retaining native49/50
without rerun. Extend audit with default-preserving grid size and re-audit retained
passed49 and failed46 offline; archive exact before-source. Keep all matched-BE
water/reaction/head/K/ledger criteria unchanged and stop first failed gate. Use
explicit execution-only budgets (e.g.150/240seconds based on measured50step cost)
with original physicalT/dt and numerical tolerances. Native temporal evidence
must remain separate from the failed1mm pressure-resolution target; do not
promote the model or run further grid sweeps automatically. Second-fit/release,
source initial/full-duration/boundary/spatial/material/physical/mechanics/FS
remain open. No app/pin/manuscript promotion, external messages or push;
supervisor active.

Evidence in Dropbox Progress/50_A1_Wet_Reference_Time_Refinement_2026-12-21: Plan.json, reference/provenance.json and summary.json, reference_100/ and reference_200/ histories/reviews. Run scripts.a1_wet_time_reference using exact qualified49 and retained42. No native process runs. The failed1mm pressure-resolution gate is explicit and must remain open.

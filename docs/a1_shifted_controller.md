# Shifted rigid origin and smaller-FD JSON profile

### N3g11e JSON-only numerical profile controls — 21 December 2026

Two native static controls pass for FD1e-8 with positive rigid origin u0=100,
E=0.1*(u-u0). Soil/ledger eta=X/1e-4 and original nonlinear head/K/rain/cap
laws remain identical. Physical empty stays eta0; rigid u is excluded from
physical inventory. Larger rigid coordinate keeps its FD perturbation near1e-6,
resolving the boundary signal while soil perturbations become100times smaller.
No engine source/pin change, recompilation or native history.

Wet-initial and retained activezero probes both pass54unknown/12rigid/nonlimited
state, complete baseline+108FDpoints, actual throughput/radius, separate soil/
boundary/time and restoration gates. Max physical residual difference6.815e-14
m³/day, throughput1.456e-14m³/day, radius relative0; complete matrix relative
1.705e-11, soil spatial4.695e-11, boundary absolute9.095e-7<1e-5. Initial eta
9.095e-13, ordinary wet-initial head6.901e-15m, inherited W-based native head
bands pass; restore errors0. Exactzero remains a finite-radius test, not a
classical inverse-law derivative limit.

Six paired physical residual/min-branch states agree within5.108e-16m³/day.
Structural template proofs show only controller reaction_origin, initial default
and reaction expression changed; noncontroller storage/flow/limiter fields remain
identical. Qualified physical emptying/zero-cap laws are reused under that explicit
conjugacy, without repeating their broad histories. Retained-domain maxu102.522
implies rigid small-update reaction scale1.026e-9m³/day, below unchanged1e-8gate.

The generic audit gained optional relative_step (default remains1e-6). Exact
before-code is archived and matches old provenance. Retained44initial and45active
outputs were re-audited offline with identical original errors and criteria
before the two new native jobs; no legacy native reruns. This documented audit
source evolution does not relabel old hashes as current. All61originals,
source/object/profile/retained/registration/harness hashes and production pins pass.

Next N3g11e-retry: predeclare exactly one50step retry of the original failed46
synthetic wet-start case using this qualified JSON profile. Reuse retained42BE
and preserve the original failed history. Make history auditing origin/FD aware
with default compatibility against the preserved failed46outputs; keep water
1e-11, reaction1e-8, head/K bands and physical ledger thresholds unchanged.
Stop before refinement on any failed gate. Static controls have not yet fixed
or qualified the transient history. Source spatial/material/full-duration/
N2d0.004754748m/observations/mechanics/FS remain open. No app/pin/manuscript
promotion or push; supervisor active.

Evidence in Dropbox Progress/48_A1_Shifted_Controller_FD_Profile_2026-12-21: Plan.json, exact before-audit source, native/provenance.json, law_reuse.json, legacy_* offline reviews, both static states/matrices/samples and physical_template_reuse_proof.json. Run scripts.a1_shifted_controller_controls with exact44/45/42/47 directories and before-audit path.

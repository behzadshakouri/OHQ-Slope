# Coupled cap activation: diagnosis and verified pilot

Latest: [refinement review](a1_cap_refinement.md) records full100 passing and
the unresolved finest-step reaction/derivative gate. The earlier pilot record
below is preserved.

One 40-node Full-candidate activation pilot now passes all original single-case
gates. The six-case activation/refinement task remains open: full100/200 and
split50/100/200 are not yet run with the balanced controller. No release,
source zero-cap history or physical validation is claimed.

## Controlled problem and independent reference

The fitted saturated source stiffness, physical lumped volumes and registered
rain loads are retained. Synthetic initial total head is10m; the12 registered
boundary nodes have a synthetic total-head cap10.001m. Every pressure remains
above1m, making storage linear and conductivity constant. These synthetic caps
replace the source cap values explicitly in a saved sidecar. Duration is
0.003/max(q/C) days; this is a short switching control, not26hour rainfall.

An independent primal-feasible working-set solver minimizes the strictly convex
backward-Euler quadratic, with A=diag(C/dt)+S, b=C*vold/dt+q and v=H-10.
Upper-bound reactions satisfy A*v+E=b with E>=0 on active caps. Same-step QP
solutions test native equations; nested2048/4096 QP histories measure time
resolution. The latter are refined BE references, not exact continuous solutions.
Two QP tests include a coupled exact bound/reaction and release on a
nonmonotone SPD matrix; one renderer test passes. Its initially incomplete
fixture, corrected area metadata and failed log are preserved.

## Failure and bounded diagnosis

The first fixed-tau0.01day full50 run failed at cap activation. The engine
rejected the active Jacobian and reduced timestep repeatedly; the five other
histories were not launched. All failure artifacts are retained. An independent
54unknown/12rigid matrix matches native Full to1.73e-11 relative, but both
have infinity condition approximately2.737e16, exceeding the unchanged
candidate inverse condition gate1e14. This is numerical scaling, not evidence
that the spatial equations lack a unique constrained solution.

Setting tau=dt improves condition but fails the derivative gate (46.8%relative
error): the central water probe crosses the min-function branch at the selected
reaction. That proposal was rejected, with no trajectory attempted.
One additional predicted balance, tau=1000*requested_dt at200steps, passes
Full/independent matrix error4.48e-12 relative, condition6.519e13 below1e14.
This preserves the complementarity zero set; it is explicit residual scaling,
not a changed hydraulic law or relaxed solver threshold. The existing JSON
default, production pins and all earlier benchmarks remain unchanged.

## One balanced pilot

The full50 balanced trajectory completes exactly50steps, with zero timestep
reductions and actual Full/refresh activity. All original single-case gates pass:

- Same-step QP head/reaction errors5.668e-13m /4.649e-9m³/day.
- Physical global/local water errors2.843e-14 /2.358e-14m³.
- Constraint residual3.342e-13m³/day; negative reaction magnitude7.157e-14m³/day.
- Cap violation0; controller-head and constant-K errors0.
- Maximum reaction1.715203m³/day; minimum pressure4.3m.
- Nested-reference head difference2.004e-8m; fine-BE head error1.616e-6m.

A NumPy boolean prevented JSON serialization after this completed native run.
The failure and pre-fix code were preserved. A strict identical-input re-audit
copied the original raw/details byte-for-byte; no native rerun occurred.
Model/template/initial/spatial-payload comparisons also prove the legacy default
inputs remain unchanged. Source/object/profile hashes, including archived old
profile versions, and all61 original delivered files were checked.

## Concrete next work

Reuse the balanced full50 pilot and cached full reference histories. Run only
full100/200 and split50/100/200 under a newly saved finite continuation scope;
verify original reaction/condition/time-order gates before closing activation.
Then qualify coupled release using retained synthetic activation states, followed
by source-compatible zero-cap/saturation histories. Source lagged active-set
semantics remain distinct from exact complementarity. Spatial extrema/material-
area/refinement/physical observations/mechanics/calibration/FS gates and N2d
pressure time error0.004754748m remain open. No production/app/manuscript changes.

The fixed-tau benchmark remains the default for reproducing its failure. The
research driver exposes an explicit --balanced-constraint option; it is not a
production promotion. Do not repeat full50 while completing the five remaining
cases.

Evidence: Dropbox `Progress/33_A1_Coupled_Cap_Activation_2026-12-20`.

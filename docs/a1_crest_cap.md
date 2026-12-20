# Local A1 crest cap and excess-water accounting

This native control uses one real A1 Soil cell under a flat crest, plus finite
rain and excess-water mass ledgers. Its 1 m² face, 0.5 m depth and unit width give
0.5 m³ bulk volume. The crest is at 5.7 m and cell centroid at 5.45 m. Both
calibrated top-region materials and crest pressure caps are taken from the
registration; rainfall 30 mm/h becomes 0.72 m/day × 1 m².

For crest total-head cap `Hb=5.7+hp`, conductivity `Ky`, half-distance `d` and
face area `Af`, the local boundary equations are

`G = Af*Ky/d`, `qcap = G*(Hb-Hcell)`,

`E = max(R-qcap,0)`, `net_infiltration = R-E = min(R,qcap)`.

A prescribed rain link transfers `R` from its finite ledger to Soil. A separate
Soil-to-excess link transfers `E`; all three storages close the water balance.
The recovered face head is `Hface=Hcell+(R-E)/G`, so `Hface<=Hb`, `E>=0` and
`E*(Hb-Hface)=0`. A zero-rain over-cap state can drain Soil into the excess
ledger; excess is not restricted to freshly falling rainfall.

This is a finite-volume boundary complementarity candidate. It does not duplicate
the supplied FEM's nodal active-set thresholds/timing or model an explicit
surface-water inventory. The face cap is distinct from the centroid pressure.
There are no internal spatial exchanges in this control.

## Verification

```sh
python3 -m validation.a1_crest_cap \
  --registration /path/to/registration.json \
  --output /path/to/new/crest-controls
```

Eighteen cases cover both fits, 50/100/200 steps and three modes: below-cap rain,
rain-to-cap activation and zero-rain relief. All pressures stay positive, so
`C=V*Ss` and `Ky` are constant. Independent references include the exact continuous
linear/exponential solution and a closed algebraic backward-Euler recurrence
for the piecewise boundary law, evaluated on actual native output intervals.

All eighteen pass. Maximum native/BE head difference is 2.21e-12 m; global mass
and rain-inventory errors are at most 1.46e-13 m³, and local endpoint ledger
error is at most 1.12e-15 m³. Flow-law, face-cap and complementarity errors are
zero at saved precision. The active-cap/relief time-refinement ratios are
1.968–1.995. The finest continuous-head error reaches **0.001340 m**, retained
as time-discretization uncertainty. The below-cap branch is linear in time and
backward Euler is exact; its ~1e-12 m error is roundoff, so a convergence ratio
has no meaningful interpretation there.

Five focused reference tests pass. The initial test fixture had insufficient
conductivity to start below the specified activation threshold; its guard
correctly rejected it. The failed log is retained, the synthetic fixture is now
compatible, and rejection itself is tested. The actual registered materials
already satisfy the benchmark conditions; no native inputs were changed.

The completed native adapter is archived with matching recorded hashes. A later
postprocessing cleanup separates nonnegative excess (rate units) from the face
cap (head units); all eighteen saved histories were re-audited and one bounded
native regression passed. No repeated eighteen-case suite or equation change.

## Limits

This qualifies saturated local cap/excess accounting and time integration, not
unsaturated wetting, a stored pond, inclined seepage, rainfall/corner mapping or
a full slope. N2d wet/dry pressure uncertainty and the spatial sign/spectrum
gates remain. Next are registered rain/corner load controls and inclined
one-way seepage, followed by unsaturated cap controls. Production pin/app and
manuscript remain unchanged.

Evidence: Dropbox `Progress/19_A1_Crest_Cap_Controls_2026-12-20`.

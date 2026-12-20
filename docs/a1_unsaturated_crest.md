# Dry cap-limited A1 crest wetting

This control reuses the crest-cap JSON and actual A1 Soil laws while pressure
remains negative. Both calibrated top materials start at `h=-1 m`; the continuous
reference ends at `h=-0.8 m`. Rain is 0.72 m³/day on a 1 m² face above a 0.5 m³
cell. Unsaturated conductivity limits infiltration throughout, so excess water
is positive and the recovered boundary head stays at the registered crest cap.

The conserved-water equation is

`V*dtheta(h)/dt = q(h)`,

`q(h) = min(R, Af*Ky(h)/d*(Hcap-zc-h))`, `E=R-q(h)`.

Finite rain/Soil/excess ledgers close mass. The cap applies to the reconstructed
face, while the soil centroid remains unsaturated. No internal spatial exchanges
or explicit surface-water inventory are introduced.

## Independent references and result

```sh
python3 -m validation.a1_unsaturated_crest \
  --registration /path/to/registration.json \
  --output /path/to/new/dry-cap-controls
```

Six native cases cover both fits at 50/100/200 steps. Continuous reference time
comes from the independent travel integral `integral V*C(h)/q(h) dh`, using
2048/4096 Simpson panels. At each native observation time, root inversion of a
partial-panel integral determines reference pressure; histories are not shifted
or rescaled. A separate scalar backward-Euler pressure root checks the actual
native storage update on each native interval. Its fixed local bracket is
rejected if lost, rather than silently changing branches.

All six pass, with the requested step counts. Native/implicit head difference
is at most 7.26e-12 m; nested reference difference is at most 8.89e-16 m.
Global/rain/local mass errors are at most 2.03e-13 m³, flow-law error is at most
1.12e-16 m³/day, and face-cap/complementarity errors are at most 1.43e-14.
Time-refinement ratios are 2.015–2.032. The largest finest continuous-pressure
error is **0.000805 m**, retained as numerical time uncertainty.

Dry wetting durations are approximately **0.6030 days** (full fit) and
**1.1659 days** (split fit). These are synthetic component-control durations,
not the experimental 26-hour rainfall history. Cap infiltration varies with the
evolving negative-pressure conductivity; this is not a fixed saturated-K replay.

Three new reference tests and five prior crest-reference regressions pass.
Extracting the common native renderer preserves all six prior saturated model
variants byte for byte, without rerunning the old eighteen-case suite. Existing
material/cap JSON bytes remain unchanged.

## Remaining gates

This control does not cross saturation, evolve inclined seepage or couple native
gradients/spatial exchanges. Retain the N2d conditioning/time uncertainty and the
spatial sign/spectrum failure. Evolving seepage and cap-switching controls remain
useful, but a separately bounded spatial-method decision is needed before full
native history runs. That decision may assess a native conservative element
assembly against the supplied FEM, retaining the governing laws and explicit
consistency/conservation/stability/extremum checks; no method or criterion is
changed here. Physical validation and FS UQ remain gated.

Evidence: Dropbox `Progress/22_A1_Unsaturated_Crest_Cap_2026-12-20`.

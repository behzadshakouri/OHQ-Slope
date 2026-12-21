# Source-forced pre-activation element histories

The registered A1 nodal rain, fitted initial states and all 12 cap controllers
now run together on the 40-node native Full-Jacobian research model. Six
trajectories cover both fitted variants at 50/100/200 steps. This verifies
pre-activation coupling only: every controller stays inactive, with a strictly
positive head margin to its cap. Switching is a separate remaining gate.

## Equations and bounded scope

The physical nodal balance is `dX/dt=q-F(X)-E`, where `X=V*W(h)`, `q` is the
registered source rainfall and `F` is the independently computed weak-form
triangle residual, including gravity and evolving three-vertex conductivity.
The controller solves `min(E,(Xcap-X)/tau)=0` using the previously verified
normalized rigid coordinate. In this bounded experiment `E=0` throughout.
Source rainfall retains 0.288 geometric +0.0045 corner =0.2925 m³/h.
The actual fitted source initial suction is used, rather than the earlier
synthetic -1 m nonlinear-control state.

Duration is predeclared as `0.03/max(abs((q-F)/C))` days from the initial
pressure rate, with `C=V*dW/dh`. This is an initial coupling test, not a
26-hour rainfall reproduction or near-failure experiment.

Durations are 0.100537723 minutes (full) and
0.0870322079 minutes (split), approximately six and five seconds.

An independent conserved-water RK4 reference includes the same registered
rain forcing and weak-form residual. Nested 2048/4096 panel histories are
cached; saved native times use partial-panel evaluation. Reference water
inventory increases by exactly the prescribed rain integral within its gate.
The native model has actual finite Rain/Collector water baths. Its physical
inventory excludes all dimensionless controller coordinates. Each node and
bath has a backward-Euler flux ledger; unlimited/accepted element flows are
also compared. Controller heads must match their associated physical nodes,
checking the new connections do not pollute element conductivity queries.

Source terrain-coordinate sensor weights are applied to saved raw pressure
heads and to the independent reference. Sensor histories are archived separately;
these are derived readouts of native outputs, not new experimental observations
or independent native sensor blocks. P1 observations remain unavailable.

## Actual evidence

Six native histories pass. Numerical maxima from the saved results are:

- Nested-reference pressure difference 2.4633628e-12 m;
  reference forced-water ledger error 9.427539e-14 m³.
- Native physical global/local water ledger errors
  1.1723955e-13 / 1.1831779e-13 m³.
- Constitutive pressure/element flow errors
  8.8817842e-16 m / 1.9515639e-18 m³/day.
- Prescribed rain link/reaction-constraint/controller-head errors
  0 m³/day /
  0 m³/day /
  0 m.
- Finest continuous nodal pressure error 5.6652703e-09 m; time-refinement
  ratios 2.000044–2.000092.
- Mapped continuous sensor pressure error across all saved cases
  2.5696778e-10 kPa.
- Minimum cap head margin 1.8272948 m;
  minimum normalized coordinate 1.

Actual requested step counts and Full/refresh activity pass, with assembly
counts [100, 200, 400].

Two focused tests pass for source initial-state/forced-water reference and
applied renderer/controller integration. Original raw initial zero placeholders
are retained on disk; audit arrays use the declared initial state explicitly.
The generated `uncoupled_spatial_expected.txt` is the initial Soil-only spatial
derivative payload, not an augmented-controller DAE Jacobian claim.
All 61 supplied files, profile/source/object hashes and copied immutable console
are checked. Production engine and app pins are unchanged.

```sh
OPENBLAS_NUM_THREADS=1 python3 -m scripts.a1_source_forced \
  --source /path/to/isolated/candidate --build /path/to/its/build \
  --registration /path/to/reviewed/registration.json \
  --output /path/to/new/source-forced-controls
```

## Remaining gates

Next qualify bounded coupled cap activation/release with an independent
complementarity reference, then extend source-forced histories through the
switches. The source uses lagged active-set updates and 1e-3 m activation
excess; exact native complementarity remains a declared algorithmic difference.
No switching, long-duration agreement, spatial monotonicity, material-interface
resolution, physical validation or FS claim follows from these early histories.
The N2d coupled pressure time error of 0.004754748 m remains open, as do missing
selected-final GeoStudio histories/modules and pending physical observations.

Evidence: Dropbox `Progress/32_A1_Source_Forced_Inactive_2026-12-20`.

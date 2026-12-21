# Closed nonlinear unsaturated element trajectories

Six real-Soil controls now evolve the 40-node source-compatible element model
with dynamic three-node conductivity and candidate Full water derivatives.
Both fits start at uniform pressure -1 m under gravity, with closed boundaries
and 50/100/200 steps. Duration is `0.03/max(initial |dh/dt|)`, approximately
19.56/36.45 minutes for full/split; these are synthetic component windows.

The independent conserved-storage reference integrates `dX/dt=-Fspatial(X)`
with RK4 on 2048/4096-panel grids cached once per fit. A short partial RK4 step
evaluates each actual native observation time. Neither measured histories nor
native times are shifted or linearly interpolated. Compressed reference water
arrays, time grids, units and native raw outputs are retained.

```sh
OPENBLAS_NUM_THREADS=1 python3 -m scripts.a1_element_nonlinear \
  --source /path/to/isolated/candidate \
  --build /path/to/its/up-to-date/build \
  --registration /path/to/registration.json \
  --output /path/to/new/nonlinear-controls
```

All six pass:

- Reference resolution ≤1.88e-14 m; reference/global/local water errors
  ≤3.56e-15/1.78e-15/5.23e-16 m³.
- Constitutive pressure and flow-law errors ≤3.34e-16 m and 3.13e-17 m³/day.
- Finest continuous-pressure error ≤2.46e-5 m; refinement ratios 1.985–1.994.
- Pressure stays within [-1.00944,-0.98462] m; conductivity changes by up to 9.35%.
- Negative hydraulic dissipation is zero at saved precision.

Native effective settings confirm Full and per-iteration refresh; live assembly
counts are 100/200/400 for 50/100/200 steps. Source/object/profile hashes and a
read-only copied console identify the experimental backend. The production pin
and console are unchanged. Two focused reference tests verify RK order/exchange
conservation and cached partial-time evaluation.

This qualifies closed unsaturated element dynamics in the tested window. It
leaves saturation and boundary switching, source extremum/material-area errors,
spatial/sensor refinement, actual histories and physical/FS validation open.
Next is a bounded nodal boundary-reaction constraint test; its proposed
[water-cap formulation](a1_node_constraint_design.md) still needs native proof.

Evidence: Dropbox `Progress/28_A1_Nonlinear_Element_Transient_2026-12-20`.

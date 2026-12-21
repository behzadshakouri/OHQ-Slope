# Zero-pressure nodal cap conditioning

The normalized rigid reaction controller passes 36 isolated native controls
at a zero-pressure water cap, using the full and split A1 fitted nodal materials.
This extends the positive-cap benchmark; it does not qualify a coupled slope
history or provide physical validation.

For physical volume `V`, water storage `X` and material water law `W(h)`,
`Xcap=V*W(0)`. The unchanged JSON controller solves
`min(E,(Xcap-X)/tau)=0`, with `E=qscale*(u-1)` and fixed
`qscale=0.01 m³/day`, `tau=0.01 day`. Its dimensionless rigid coordinate `u`
is excluded from physical inventory.

## Scope and reference

Both fitted materials use nodal layer multiplier 1. Volumes are 1, 0.37 and
0.010118343195266279 m³ (the minimum source coarse-mesh lumped volume).
Activation starts at -0.1 m, with +0.01 m³/day for twice the exact cap event
time. Release starts at the cap with -0.01 m³/day withdrawal for half that
time. Each is solved at 50, 100 and 200 steps using the isolated Full-Jacobian
candidate. Withdrawal is a synthetic control, not rainfall.

The independent implicit reference is
`Xnew=min(Xold+dt*R,Xcap)`,
`Enew=(Xold+dt*R-Xnew)/dt`.
The continuous water reference is `min(X0+R*t,Xcap)`. These water trajectories
coincide at saved times for this prescribed forcing. Reaction is compared with
the interval-compatible implicit value at the switch.

Near saturation, inverse retention is ill-conditioned. The predeclared
volumetric-water tolerance `1e-11` (inherited from N2d) maps each continuous
reference value to the pressure interval
`[W_inverse(Wref-1e-11), W_inverse(Wref+1e-11)]`.
Raw saved pressures must lie in this interval. Point pressure error is also
reported; the earlier positive-cap 1e-8 m point tolerance is not used here.
For positive water excess the inverse includes specific-storage compression.

## Actual evidence

All 36 native cases pass, with exact requested step counts and effective Full
assembly verified from solution details:

- Volumetric water error ≤6.76e-15; water tolerance 1e-11.
- Saved point pressure error ≤2.986e-6 m; all pressures satisfy the declared
  inverse-water band, whose maximum width is 6.99935e-5 m.
- Reaction/constraint errors ≤7.71e-13 / 1.45e-13 m³/day.
- Physical global/local ledger errors ≤1.67e-13 / 1.64e-13 m³.
- Water cap violation ≤1.45e-15 m³; negative reaction and transfer-law error 0.
- Minimum accepted normalized coordinate 1.

Three focused conditioning/render/reference tests and three existing renderer
regressions pass. The below/activation/release default positive model and
Jacobian-reference files are byte-identical to their prior versions; the old
native suite was not rerun. Zero-cap controls omit an expected classical
Jacobian at the nonsmooth switch. Initial all-zero observation placeholders
are replaced only in the audit with the declared initial state; original raw
files and separately reported saved-native pressure errors are retained.

Source, object, candidate binary, input and profile hashes are retained. All
61 supplied source files are unchanged. Production OHQ and jsoncpp pins are
unchanged; this uses the isolated research candidate only.

```sh
OPENBLAS_NUM_THREADS=1 python3 -m scripts.a1_zero_cap \
  --source /path/to/isolated/candidate \
  --build /path/to/its/up-to-date/build \
  --registration /path/to/reviewed/registration.json \
  --output /path/to/new/zero-cap-controls
```

## Next gate

Register source nodal rainfall, pressure-cap ownership and sensor interpolation,
then qualify bounded boundary-coupled element histories. These controls have no
spatial flow or evolving element conductivity. Source extrema/nonmonotonicity,
material-area resolution, boundary histories, refinement, physical observations,
mechanics and FS uncertainty gates remain open. The N2d coupled pressure time
error of 0.004754748 m remains an unresolved numerical contribution.

Evidence: Dropbox `Progress/30_A1_Zero_Cap_Conditioning_2026-12-20`.

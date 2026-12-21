# Positive nodal water-cap reaction controller

A custom JSON controller now enforces an upper water cap on a physical A1 Soil
node using an algebraic reaction, without a penalty conductance. Let
`Xcap=V*W(hcap)`, `E` be outward water reaction, and

`u=1+E/qscale`, `E=qscale*(u-1)`,

`phi=min(E,(Xcap-X)/tau)`.

The rigid balance solves `phi=0`. This gives `E>=0`, `X<=Xcap` and complementary
activity. Normalizing the unknown places zero reaction at `u=1`, preserving
finite-difference resolution and keeping the accepted coordinate positive.
The fixed benchmark scales are 0.01 m³/day and 0.01 day; they are numerical
coordinates, not fitted physical terms.

Soil→controller transfers `E`; controller→collector transfers `E+phi`.
The rigid controller residual is therefore `phi`. At accepted roots the physical
Soil/rain/collector inventory closes. The dimensionless controller coordinate is
excluded from water inventory. Its units and role are declared in the template.

## Native proof

```sh
OPENBLAS_NUM_THREADS=1 python3 -m scripts.a1_node_cap \
  --source /path/to/isolated/candidate \
  --build /path/to/its/up-to-date/build \
  --output /path/to/new/node-cap-controls
```

Nine Full-candidate trajectories cover below-cap rain, activation and release
at 50/100/200 steps. A 1 m³ DEFAULT Soil node starts at pressure 0.1 m, cap 0.2 m,
with 0.01 m³/day rain; release starts at cap with -0.01 m³/day withdrawal.
Independent implicit references use
`Xnew=min(Xold+dt*R,Xcap)` and
`Enew=(Xold+dt*R-Xnew)/dt`.
The reaction at a crossing step is interval-compatible, rather than the
instantaneous continuous rate. Native outputs are retained without clipping.

All nine pass:

- Water/pressure errors ≤1.12e-16 m³ / 4.11e-12 m.
- Reaction error ≤5.45e-13 m³/day; constraint residual ≤1.12e-14 m³/day.
- Physical global/local ledger errors ≤1.21e-13 / 1.27e-13 m³.
- Cap violation ≤1.12e-16 m³; negative reaction and transfer-law error are zero.
- Minimum accepted normalized coordinate is 1; no availability reinterpretation
  is detected by coordinate, flow and physical-inventory checks.

Two initial inactive/active Full-Jacobian controls pass independent matrices,
with exactly one rigid unknown and relative errors ≤4.92e-15. The generic harness
omits a time diagonal on rigid rows; its nonrigid behavior is unchanged. Three
focused template/reference tests pass. No engine source or production pin changes.

## Remaining gate

This verifies a positive-pressure cap in isolation. The separate
[zero-pressure conditioning controls](a1_zero_cap.md) now pass on nonunit
volumes and fitted materials with an explicit inverse-water pressure band.
Source mesh loading, coupled boundaries, active-set history differences,
extrema/material resolution and physical/FS validation remain open.

Evidence: Dropbox `Progress/29_A1_Nodal_Cap_Controller_2026-12-20`.

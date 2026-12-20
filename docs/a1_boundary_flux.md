# Inclined A1 tensor-normal boundary controls

These controls evaluate every noncrest physical boundary face on the registered
original and agglomerated meshes. Slope/left faces use atmospheric one-way
seepage; base/right faces are explicitly impermeable. Constant saturated tensors
come from each owner material and both fits. Four imposed affine head gradients
exercise hydrostatic, outward, reverse and tangential tensor contributions.
Gradients are prescribed for this boundary-algebra test; they are not supplied
as analytical gradients to a full native slope simulation.

For outward unit normal `n`, centroid-to-midpoint displacement `delta`, positive
half-distance `d=n·delta`, tangent displacement `t=delta-d*n`, diagonal tensor
`K`, `knn=n·K*n` and face area `Af`, the candidate atmospheric flux is

`G = Af*knn/d`

`Qtrial = G*(Hc-Hatm+t·g) - Af*(K*n-knn*n)·g`.

The second term matters for anisotropic tensors on inclined faces. With an exact
affine field satisfying `H(face)=Hatm=zface`, the reference is `-Af*n·K*g`.
Slope/left apply `Q=max(Qtrial,0)`; base/right apply zero regardless of the
candidate. On seepage faces, recovered pressure `(Qtrial-Q)/G` is nonpositive
and its product with outflow is zero. Sealed faces have no atmospheric-pressure
constraint.

## Native verification

```sh
python3 -m validation.a1_boundary_flux \
  --registration /path/to/registration.json \
  --derivative /path/to/mesh_derivative.json \
  --output /path/to/new/boundary-controls
```

Twelve native batches contain **2,144 face/field probes**, with at most 261
native blocks per batch. Each independent prescribed-head body has finite mass
storage and transfers its frozen one-way rate to a shared collector for one
1e-6-day step. This isolates geometry, tensor projection, switching algebra and
mass accounting from nonlinear Soil evolution.

All twelve batches pass. Raw/applied flux errors are at most 7.55e-15 m³/day.
Seepage-face pressure/complementarity and local/global mass-ledger errors are
zero at saved precision. Pure tangential head gradients generate up to
1.7523 m³/day outward flux on inclined anisotropic faces; a normal-gradient-only
formula would miss that contribution. Hydrostatic/reverse/sealed controls pass.
Three focused geometry tests verify outward orientation, positive half-distance,
normal/tangent decomposition, endpoint-order invariance and input rejection.

## Limits and next work

This does not verify evolving Soil conductivities, native LS gradients coupled
to boundary rows, unsaturated active-set behavior or the FEM's switching
thresholds. It is not a full seepage history or physical validation. The spatial
sign/spectrum gate remains open. Next are bounded unsaturated crest-cap and
seepage controls before integrating these boundary expressions with actual
native history/refinement tests. Production pin/app and manuscript are unchanged.

Evidence: Dropbox `Progress/21_A1_Inclined_Seepage_2026-12-20`.

# A1 layer-compatible native tensor diagnostics

N3c evaluates gradient and Darcy-flux expressions in native OHQ JSON on the
actual original and agglomerated A1 grids. Applied `flow` is explicitly zero;
the storage balances are inert probe anchors. This is not hydraulic evolution
or water-conservation/physical validation.

## Reconstruction and flux

For the four horizontal conductivity multipliers M_j, define a resistance
coordinate

$$r(z)=\sum_j\frac{\operatorname{overlap\ length}([z_{min},z],\mathrm{band}_j)}{M_j}.$$

Native JSON constructs inverse-distance least-squares moments and right-hand
sides from connected `(x,r)` differences and head values. It solves the 2×2
moment system internally, then transforms the result by
`gradient_z = gradient_r / own_material_multiplier`. No analytical gradient or
precomputed inverse matrix is supplied to the renderer. Coordinate and moment
expressions depend on the material profile, rather than freezing LS coefficients
for only one nominal set. Future calibration must still update a shared profile
consistently across cells.

For the current Cartesian-normal internal faces, actual centroid-to-face
half-distances define the positive normal conductance. A physical tangential
gradient correction removes centroid skew. The tensor is
`diag(Ks_base*Ka*M, Ks_base*M)`. Across horizontal material interfaces, tangential
head derivative is continuous and normal conductivity uses weighted series
resistance. The current implementation rejects unsupported off-axis internal
faces; physical oblique boundary conditions remain a later task.

The exact fields are

$$H=a x+b r(z)+c,\quad H_x=a,\quad H_z=b/M,$$
$$Q_n=-A K_{s,base}[K_a M a n_x+b n_z].$$

The vertical part has continuous normal flux across material jumps. Constant,
horizontal, layer-vertical and mixed fields therefore test more than globally
affine isotropic interpolation.

## Execute

```bash
python3 -m validation.a1_tensor_frozen \
  --registration /path/to/registration.json \
  --derivative /path/to/mesh_derivative.json \
  --output /path/to/new/frozen_checks
```

There are 48 one-step native expression runs: original/agglomerated families,
three resolutions, full/split fits and four fields. They use unit width and
fixed saturated tensor coefficients from each fit. Final observations exclude
native time-zero output placeholders. All fields and anchors are fixed; Darcy
flux is observed but never applied.

## Diagnosed interpreter issue and verified correction

The initial 48-run attempt exposed 18 failing agglomerated nonconstant cases.
The pinned console's active legacy [power operator](../OpenHydroQual/aquifolium/src/Expression.cpp)
uses a nonnegative base. Writing signed geometric squares as `delta_x^2` could
therefore make a nonzero norm vanish when coordinate differences were negative.
A native diagnostic found squared distance zero and a moment of 3.14e22.

The initial component, models, raw results and two diagnostic probes are
preserved. Signed squares now use explicit products, including the cross-moment
square in the determinant. Intended mathematical equations, physical inputs,
solver tolerances and scientific acceptance criteria were unchanged. The pinned
engine itself was not modified. A complete, bounded 48-case corrected-component
retry passes:

- Maximum native gradient error ≤7.39e-13.
- Maximum corrected face-flux error ≤2.34e-14 m³/day.
- Head and inert-anchor storage drift are zero at recorded precision.
- Uncorrected two-point flux error reaches 1.991 m³/day on the same fields,
  demonstrating sensitivity to the correction.

Four focused tests cover transformed lengths/profile guards and actual native
signed-difference/negative-cross-moment and material-jump flux regressions.
The two mesh families both meet the frozen-field criteria; this does not rank
their transient accuracy or remove the increased-skew tradeoff.

## Next gate

The registration and derivative remain non-executable. Next is independent
applied-operator/Jacobian and bounded transient assessment, reusing the existing
isolated complete-water-Jacobian candidate with verified build/source provenance
where required. Nonlocal gradients must not be enabled blindly with endpoint-only
water derivatives. Then qualify pressure sampling and rain/cap/seepage ledgers.
Keep the N2d pressure time uncertainty and actual-case refinement/physical gates.
Detailed first-attempt, diagnosis and corrected evidence is in Dropbox's
`Progress/15_A1_Tensor_Frozen_Controls_2026-12-20`.

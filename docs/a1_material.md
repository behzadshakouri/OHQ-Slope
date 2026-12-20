# Native A1 material equations

`components/a1_reference_soil.json` implements the A1 reference material laws
as an optional custom OHQ JSON block. The production app and pinned upstream
Soil component are unchanged. This is the first native bridge step, not a
complete native A1 slope simulation.

For pressure head h in metres:

$$S_e(h)=[1+(\alpha\max(-h,0))^n]^{-m}$$
$$\theta(h)=\phi[S_r+(S_{max}-S_r)S_e(h)]$$
$$W(h)=\theta(h)+S_s\max(h,0)$$
$$K_y=K_{sat}M_{layer}S_e^L[1-(1-S_e^{1/m})^m]^2,\qquad K_x=K_aK_y.$$

`theta` is retention water content. `water_content` W includes positive-head
compressible storage; native `Storage` is bulk volume times W. The block
inverts W to pressure and therefore keeps saturated theta constant while
positive pressure and Storage increase. It takes m independently of n and
reaches Se=1 rather than the stock template's 0.999 transition. `head` adds
centroid elevation to pressure head.

The adapter converts external Ks in m/h to OHQ m/day by multiplying by 24 and
alpha=0.24 kPa⁻¹ to 2.3544 m⁻¹ using 9.81 kPa/m. Residual and maximum saturation
are 0.25 and 0.92; the reference-specific m, n and L are 0.63, 2.7 and 0.5.
Positive-head specific storage is 0.001 m⁻¹. These are explicit material laws,
not a claim that their calibrated values are physically identified.

## Execute material-only checks

```bash
python3 -m validation.a1_material \
  --parameters /path/to/params_A1.json \
  --output /path/to/new/material_checks
```

This renders isolated, sealed native blocks for both parameter fits and all
three layer multipliers plus the unscaled upper zone. Ten pressure heads span
−100 to +5 m, including near-saturation and zero pressure. It compares native
pressure inversion, effective saturation, retention/total water contents,
directional conductivities and Storage against independently evaluated forward
laws. Final observations avoid the engine's initial output placeholders.
Generated native model, raw outputs, declared tolerances, build/source hashes,
inputs and per-state errors remain in the output directory. Existing outputs
and parameter sources are preserved; no SciPy is needed.

The Python guards require finite physical coefficients, theta above residual,
Se≥1e−12 and total water content below one. The JSON inverse uses a lower
Se floor of 1e−12; drier states outside the declared domain are not
qualified. The 1e−8 m absolute pressure tolerance permits roundoff when inverting
nearly saturated water contents; other quantities use 1e−10 absolute tolerance,
with 1e−10 relative tolerance. Actual native residuals are recorded individually.

## Scope and next gates

The 20 December checks pass at 80 actual material states. Maximum pressure
inversion error is 2.45e−11 m; directional conductivity errors are below
8.65e−13 m/day. Five tests cover saturated/elastic limits, unit conversion,
independent m, invalid domains, output preservation and native scalar parity.
An initial native attempt exposed unsupported `>=`/`<=` criteria syntax; its
failed artifact was preserved and the template now uses supported strict
inequalities plus Python domain checks.

These sealed scalar checks do not exercise transient capacity iteration,
spatial averaging, layer-interface flux, anisotropic skew faces, the inclined
base, rain/ponding/seepage switching or the full A1 pressure histories. Existing
stock links clamp saturation and choose different conductivity averages; do not
attach them and assume FEM equivalence. Next is a small native hydraulic control
with these laws and independently verified connector/ledger behavior, followed
by geometry and boundary mapping. Existing nonlinear/spatial gates still apply.

The first transient gate now passes: [saturated axis/interface pair controls](a1_pair.md)
verify native elastic storage, gravity, signed Darcy exchange and endpoint
ledgers. Unsaturated transient and spatial gates remain open.

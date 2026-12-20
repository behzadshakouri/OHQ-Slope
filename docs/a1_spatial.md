# Native A1 orthogonal spatial controls

N2c adds sealed, saturated one-dimensional grid controls using the existing A1
material and axis/series connector JSON unchanged. These isolate spatial,
time-integration and native implementation errors; they are not a full A1
rainfall model or a skew-grid/nonlinear spatial qualification.

## Continuous and discrete references

On x∈[0,1] m, the saturated equation is

$$S_s\partial_tH=\partial_x(K(x)\partial_xH),\qquad \partial_xH|_{0,1}=0.$$

Initial total head is 2+0.1φ(x) m. For uniform conductivity φ=cos(πx). With a
conductivity change at x=0.5 m, the first nonconstant Neumann eigenmode is

$$\phi_l=A\cos(k_lx),\quad\phi_r=B\cos(k_r(1-x)),\quad
k_i^2=\lambda S_s/K_i.$$

Continuity of head and flux gives

$$\sqrt{K_l}\sin(k_l/2)\cos(k_r/2)+
\sqrt{K_r}\cos(k_l/2)\sin(k_r/2)=0.$$

The first positive root is bracketed and bisected; flux continuity determines
B/A. The solution's mode amplitude decays as exp(−λt). Exact mode **cell
averages**, including both sides of the interface, initialize and score the
finite-volume states. Tests check the uniform cosine limit, interface head/flux
continuity and zero mean of the mode.

An independent tridiagonal backward-Euler solve checks the native discretized
implementation. Separately, explicit RK4 integrates the linear spatial
semidiscretization at T/(4N²) and T/(8N²), landing at actual native output times.
Comparing refined RK4 with the analytical mode isolates spatial error; comparing
native OHQ with refined RK4 measures time error. Native OHQ is also compared
directly with the discrete backward-Euler reference. Reference solvers are
checked against an analytical two-storage solution.

## Bounded study

```bash
python3 -m validation.a1_spatial --output /path/to/new/spatial_controls
```

The 12-run study covers x/y axes, uniform/5:1 conductivity contrast and 8/16/32
cells. There are N² native time steps over one continuum mode decay time. Cell
volumes are Δx m³; interface conductance uses two half-cell series resistances.
The material uses synthetic K_y=0.24 m/day before layer scaling, K_x/K_y=3 and
S_s=0.001 m⁻¹. Vertical cells include centroid elevation in total head. All
pressures stay positive. No experimental parameter fit or rainfall is involved.

The original raw observations remain untouched; only known initial states
replace native time-zero output placeholders in analysis. Models, logs,
observations, fixed criteria, source/binary hashes and errors are retained for
each run. New directories are required; no source or previous run is overwritten.

## Verified 20 December 2026 results

All 12 native controls pass their frozen criteria:

- Native/discrete backward-Euler head difference ≤4.65e-13 m.
- Global storage residual ≤1.67e-16 m³; individual-cell endpoint ledger residual
  ≤6.36e-17 m³; Darcy flow matches the registered conductances at recorded precision.
- RK4 resolution difference ≤2.11e-10 m (criterion 1e-7 m).
- Uniform-grid spatial errors: 0.00046129 → 0.00011747 → 0.000029503 m.
- Layered spatial errors: 0.00057917 → 0.00017907 → 0.000049128 m.
- Spatial refinement ratios exceed 3.23; finest spatial error is below 0.05 mm.
  Finest native time error is ≤0.000017913 m, reported separately.

Five tests cover mode mathematics, independent linear-reference solvers,
geometry guards and actual layered native dynamics/ledgers. No threshold or
model equation was changed after results. The bounded plan and full evidence
are in Dropbox's `Progress/10_A1_Spatial_Controls_2026-12-20`.

## Remaining gates

This closes the **saturated orthogonal portion** of N2c. Unsaturated spatial
accuracy, saturation crossing, dry/wet and skew-face/gradient behavior remain
open before full inclined-base/rain/ponding/seepage mapping. The external FEM
uses different nodal/element averaging: continuum accuracy of this synthetic
finite-volume control does not establish FEM equivalence or physical validation.

The [one-cell wet/dry transition controls](a1_transition.md) now pass their
water/event criteria, with explicit near-zero conditioning and remaining
pressure time error. Unsaturated spatial and skew/boundary gates remain open.

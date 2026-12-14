# Polygon stress and maximum-principle audits

These offline checks separate conservation, constitutive consistency, temporal
sensitivity and extremum preservation. They do not qualify the polygon
rainfall model for experimental inference or FS uncertainty.

## A demonstrated limitation

`validation.polygon_stress.operator_audit` assembles the sealed constant-K=1
linear head operator from the existing corrected face geometry. Volumetric
head capacity is set to one. Python assembles coefficients for an algebraic
audit; hydraulic time integration remains in OHQ.

```text
dH/dt = A H
```

Volume-weighted column sums check paired conservation; row sums check constant
head preservation. For a receiver i and donor j, a negative off-diagonal
`A[i,j]` gives a constructive counterexample: an initially nonnegative unit
pulse at j has H[i]=0 but dH[i]/dt<0. Conservation and affine consistency alone
do not exclude this behaviour. For background, see
[Droniou's finite-volume review](https://arxiv.org/abs/1407.1567), which treats
coercivity and discrete minimum/maximum principles as separate properties.

The current corrected stencil has such entries on the clipped slope meshes.
An orthogonal rectangular control has nonnegative off-diagonal entries.
The audit reports a specific donor/receiver witness and retains the full
operator; it does not infer instability, eigenvalues or a universal error size.

## Native counterexample

The native witness reuses the stock OHQ `Groundwater cell` storage/head law,
with unit specific storage and exact polygon volumes, and the corrected JSON
face expressions at constant K=1 m/day. Its equilibrium total head is 1 m;
a single cell starts 0.001 m higher. Boundaries are sealed. The current native
water Jacobian is refreshed every Newton iteration. This linear diffusion benchmark has no
Richards constitutive law, rainfall or surface collectors.

Over one minute, both 30- and 15-second native controls develop a head below
the initial 1 m minimum while conserving water. The undershoot is about
2.2–2.4 micrometres for this 1 mm pulse. This is a reproducible counterexample
to unconditional lower-bound preservation, not an estimate of flume error or
evidence of catastrophic instability. Reducing the step does not remove it
in these two controls.
Matched native orthogonal controls retain the lower bound at both steps.

Native `flow` observations apply a quantity's outflow limit; observed
`darcy_flux` has no `applylimit` flag and exposes the unscaled expression.
This follows the pinned `observation.cpp`, `Object.cpp` and `Quan.cpp` paths.
The witness records both rates and detects no accepted-state limiting.
OHQ's water-availability limiter does not by itself guarantee head extrema
preservation. Observations do not reveal rejected Newton iterates or attempted
time steps, so accepted-state agreement is not a full internal limiter trace.

## Water-Jacobian scope correction

The pinned `System.cpp` Newton branch applies `jacobian_assembly=Full` only
when `transport` is true. Water balance instead calls `JacobianDirect`, which
differentiates each link with respect to its source and destination only.
The corrected gradient expression depends on neighbours of both endpoints.
The algebraic audit records nonzero operator entries outside one-hop
connectivity, demonstrating the missing water-Jacobian couplings.

Our earlier documentation incorrectly described the setting as a complete
water Jacobian. Refreshing its current endpoint-only matrix is not the same
as including those derivatives. Native residual iterations may still converge,
but difficult near-saturation regimes need a verified assembly extension.
The source review does not establish that this is the sole cause of every
failed run.

The native linear control is also checked independently against the complete
backward-Euler head equation, so its observed undershoot can be compared with
the actual discrete residual rather than inferred from global mass balance.
Any engine extension belongs in an isolated upstream branch with full versus
assembled Jacobian checks before deliberately changing the dependency pin.

An [isolated full water-Jacobian candidate](water_jacobian.md) now supplies
complete residual differences and independent native derivative controls. Its
patch is retained separately; the production dependency remains pinned. Dense
assembly cost, spatial extrema and transient accuracy remain separate gates.

## Nonlinear trajectory audit

Saved polygon rainfall runs can be audited without rerunning hydrology.
The audit checks exact volume×theta storage, H=z+psi, native retention and
compression consistency, pressure/head ranges, compressed cell-state counts,
the smallest cell's response and observed limiter modifications. Raw values
are retained without clipping. Theta above nominal theta_sat can represent
the documented compressible storage branch; the audit does not label it an
invalid pore fraction automatically.

An advisory global-head envelope uses initial cell heads and zero-pressure
surface elevations. Excursions are reported for diagnosis, separately from
water-budget and constitutive checks. It is not presented as a proved bound
for every nonlinear/atmospheric discretization. Native failures remain failed
outcomes rather than successful incomplete trajectories.

```sh
python3 -m validation.polygon_stress saved-rainfall.json \
  --output results/trajectory-stress.json
python3 -m validation.polygon_stress geometry.json --operator \
  --columns 4 --layers 7 --output results/operator.json
python3 -m validation.polygon_stress geometry.json --native-witness \
  --columns 4 --layers 7 --step-seconds 15 --output results/native-extremum.json
python3 -m unittest discover -s tests -p test_polygon_stress.py -v
```

Geometry JSON contains `polygon_m`; a saved rainfall result can instead supply
its existing mesh. Choose new output paths; previous outcomes are preserved.
The regression suite checks detection of the documented failure. Its passing
status is an implementation result.

## Decision gate

Assess an extremum-preserving formulation or a documented, bounded correction
before physical inference. Recheck conservation, affine limits, rectangular
equivalence and nonlinear accuracy after any change. Reverting blindly to
two-point skew flux would reintroduce the earlier affine inconsistency.
Longer rainfall refinement and physical comparison remain separate gates.

# Native A1 unsaturated steady spatial controls

N2e checks horizontal unsaturated steady-throughflow and vertical hydrostatics
using the existing A1 material, series connector and prescribed-head bath JSON.
No production component or constitutive equation changes.

## Independent spatial references

For horizontal flow with layer factor M(x), define

$$F(h)=\int K_{base}(h)\,dh,\quad R(x)=\int_0^x\frac{ds}{M(s)}.$$

With boundary heads −0.4/−0.2 m on [0,1] m, the continuous steady solution is

$$F(h(x))=F(h_L)+[F(h_R)-F(h_L)]R(x)/R(1),$$
$$Q=-A[F(h_R)-F(h_L)]/R(1).$$

Composite Simpson integration at 8192/16384 panels and monotone-transform
inversion resolve this continuous reference. A material contrast of 0.2 begins
at x=0.5. The homogeneous case has M=1 everywhere.

Independently, nested monotone bisection shoots a constant flux through each
**discrete** half-distance series resistance. This initializes native OHQ at
the discrete steady solution. Native throughflow, state drift and full mass
ledgers then verify the operator; comparing native/discrete profiles and fluxes
with the continuous Kirchhoff solution measures spatial error. This is a steady
operator test, not transient nonlinear spatial verification.

For the vertical controls, total head is exactly −0.1 m and pressure is
h(z)=−0.1−z. This gives an independent strictly unsaturated hydrostatic reference,
including a material interface.

## Execute

```bash
python3 -m validation.a1_steady_space --output /path/to/new/steady_controls
```

Twelve native runs cover horizontal/vertical controls, uniform/5:1 contrasts and
8/16/32 interior nodes. Prescribed boundary nodes sit at 0/1 m; interior nodes
are i/(N+1), with unit-area control volumes Δx. Thus the interface lies between
nodes. Boundary baths record exchange rather than represent missing physical
end-cell soil storage. The full bath-plus-interior network is mass audited;
its storage is not presented as the full physical 1 m soil inventory.

Runs retain all native files, fixed criteria, hashes, continuous/discrete
profiles and ledgers. The native initial-output placeholders are replaced only
in analysis by known model initial states; original raw files remain unchanged.

## Verified 20 December 2026 results

All 12 frozen-plan controls pass:

- Native/discrete steady head error and hydrostatic drift ≤3.61e-16 m.
- Continuous reference-resolution head difference ≤5.92e-10 m.
- Global mass residual zero at recorded precision; local endpoint ledger
  residual ≤5.99e-15 m³; flow mismatch ≤2.71e-15 m³/day.
- Uniform head errors: 0.00061624 → 0.00017576 → 0.000046457 m.
- Layered head errors: 0.0016050 → 0.00055229 → 0.00016578 m.
- Head refinement ratios exceed 2.90; flux-error ratios exceed 3.56. Node spacing
  is 1/(N+1), not exactly halved between these grids.
- Finest relative flux errors: 0.0463% uniform and 0.00470% layered.

Five tests cover constant-conductivity analytical limits, independent discrete
shooting, transform/input guards, actual nonlinear native throughflow and
vertical hydrostatics. No retries or scientific threshold changes were needed.
Evidence is in Dropbox's `Progress/12_A1_Unsaturated_Spatial_2026-12-20`.

## Remaining scope

These are one-dimensional steady/hydrostatic spatial controls. Transient
nonlinear wetting-front refinement, skew gradients, inclined-base geometry and
rain/ponding/seepage mapping remain. The transition pressure time error from
[N2d](a1_transition.md) remains visible. Full A1/FEM agreement and physical
validation are not inferred from these controls.

Next, register the actual A1 geometry, material regions, sensors and boundary
support as N3a preflight. Registration can proceed while executable skew/transient
and boundary gates remain open; it does not promote the case to validated use.

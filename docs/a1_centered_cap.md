# Centered-water positive-cap controls

Latest: [spatial release controls](a1_centered_release.md) now pass both fits
and all three time resolutions. Source unsaturated/zero-cap qualification remains open.

Custom JSON centered-water coordinates resolve the failing finest-step reaction
control while retaining the original global1e-8m³/day tolerance. Two scalar
controls, one complete native DAE matrix and the full200 pilot pass. Three new
split trajectories then complete the six physical activation/time controls,
reusing the qualified full50/full100/full200 outputs. Earlier failed variants
remain preserved and are not retroactively marked passed.

## Governing coordinate map

Use a common mu=1e-4m³ and `eta=eta0+(X-X0)/mu`, hence
`X=X0+mu*(eta-eta0)`. Every physical connector balance uses `Q/mu`; physical
flow observations recover Q in m³/day. A common scale is essential for exact
connector cancellation. Different constant offsets do not affect conservation.
Soil eta0=1; Rain uses1+abs(rain integral)/mu to stay positive throughout the
bounded control; Collector uses1. The rigid reaction coordinate is excluded
from physical water inventory.

For the positive saturated branch, C=V*Ss and
`H=H0+mu*(eta-eta0)/C`, algebraically the same linear physical storage law.
Caps use `eta_cap=eta0+C*(Hcap-H0)/mu` and gap
`mu*(eta_cap-eta)`, avoiding subtraction of large inventories. The physical
reaction and complementarity remain E=qscale*(u-1) and min(E,gap/tau)=0.
Transfer/closure native flows are E/mu and(E+phi)/mu; physical ledgers use E
and E+phi. The fitted saturated K, element stiffness, gravity through total
head and original rain weights are unchanged. All normalized quantities and
physical quantities have explicit separate units and observations.

Generated templates are isolated clones; production Soil, engine and pins are
unchanged. This positive-branch affine law is not a generic unsaturated material
implementation. Normalized-coordinate positivity is a limiter-safety check,
not a physical maximum-principle claim or proof of correct emptying behavior.

## Actual evidence

Scalar activation/release at50steps pass physical inventories, known capped
implicit water/reaction histories and scaled-flux checks. Their maximum head/
water/reaction errors are1.333e-12m/1.333e-15m³/1.570e-13m³/day; minimum physical
coordinate0.5. Constitutive physical-water error≤5.56e-17m³.

The54unknown/12rigid active Full matrix passes relative error1.661e-10,
initial/restoration errors0 and condition6.578e8, below the unchanged1e14 gate.
The full200 centered pilot passes the **original global** QP comparison:
head1.675e-14m and reaction2.486e-11m³/day. Physical global/local water errors
are1.918e-15/5.551e-17m³; cap residual/violation and negative reaction0.
Constitutive water error≤2.221e-16m³. Accepted physical coordinates stay above
0.9999979; rigid reaction coordinate≥1. This changes representation rather
than loosening the previously failed rate criterion.

The three split50/100/200 centered histories also pass all original and added
physical/coordinate/constitutive gates. Across four centered spatial histories,
maximum global reaction error is3.4154457e-11m³/day. Across all six retained/new
physical controls, maximum head/reaction errors are5.6678097e-13m/7.8795986e-09m³/day,
physical global/local water errors3.907985e-14/2.3571894e-14m³.

Time-refinement ratios span1.964755–2.049159. Finest fine-BE reference
head errors are3.902e-7m(full) and1.915e-7m(split). Nested2048/4096 QP references
have resolution≤2.004e-8m. These are refined discrete references, not exact
continuous solutions.

Full50/full100 use their earlier physical-water coordinates/10m³ auxiliary
stocks, while full200 uses centered coordinates/smaller stocks. This difference
is explicit. Each independently matches the same physical BE problem much more
closely than its truncation error; the retained files are not represented as
one identical augmented model. Exact model/template/initial/raw/result/binary
checks retained all three qualified full histories without reruns. Only three
new split histories and one split reference pair were generated. All61 original
delivered files and source/object/profile hashes were verified.

## Remaining gates

Next qualify *spatially coupled release* from the retained activation states,
with an independent reference and explicit right-limit reaction/positive
coordinate handling. Scalar release alone does not qualify that transition.
Then extend actual source zero-cap/saturation and rainfall histories; the source
lagged active-set algorithm remains distinct. Spatial nonmonotonicity/extrema,
material-area/refinement, observations, mechanics/calibration/FS and earlier
N2d pressure-time error0.004754748m remain open. No production/app/manuscript
promotion follows from these synthetic positive controls.

Evidence: Dropbox `Progress/36_A1_Centered_Water_Controls_2026-12-21` and
`Progress/37_A1_Centered_Activation_Completion_2026-12-21`.

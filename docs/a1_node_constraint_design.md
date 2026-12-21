# Nodal water-cap reaction formulation and gates

The positive-pressure prototype is [verified separately](a1_node_cap.md). Its
source-mesh and zero-pressure applications remain unverified.

For physical nodal water `X` and `Xcap=V*W(hcap)`, use the dimensionless rigid
coordinate `u=1+E/qscale`, with outward flux `E=qscale*(u-1)`, and

`phi=min(E,(Xcap-X)/tau)=0`.

Positive fixed `qscale` and `tau` change numerical coordinates and conditioning,
while preserving the complementarity root: `E>=0`, `X<=Xcap`, complementary
activity. The offset keeps zero reaction at coordinate 1 for native perturbation
scaling and avoids interpreting a negative flux guess as negative stored water.
These scales must be frozen and assessed, rather than fitted to observations.

Soil→controller transfers `E`; controller→collector transfers `E+phi`.
The controller's rigid balance is exactly `phi=0`. Physical Soil/rain/collector
mass then closes; the dimensionless rigid coordinate is excluded from inventory.
Unique incident properties provide the controlled physical water and head.
The positive benchmark checks accepted coordinates, reaction sign, physical
ledgers and inactive/active Full matrices.

The next benchmark must exercise zero-pressure water caps, nonunit physical
volumes and the fitted porosities. Near saturation, small water error can map
to a much wider negative-pressure interval; use a predeclared constitutive
conditioning band and retain raw pressure. Do not silently reuse the positive-
branch point-head tolerance or clip numerical observations. Activation/release,
rigid availability semantics and full mass accounting must remain explicit.
Only after those gates should source node constraints, forcing, sensors and
coupled native histories be integrated. No full-case boundary or physical
qualification follows from the isolated positive prototype.

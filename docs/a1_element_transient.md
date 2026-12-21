# Closed native Soil/element transients

Six closed pulse controls now apply the element exchanges to real A1 Soil on the
40-node coarse mesh, both fits and 50/100/200 steps. Initial total head is 10 m
with a 0.001 m positive pulse at the source operator's extremum-witness donor.
All pressures remain above 1 m, so conductivity stays saturated and constant.

The unchanged pinned console uses Endpoint on this qualified branch. N3g3
compared its saturated operator with candidate Full and independent stiffness;
that justification does not extend to unsaturated third-node derivatives.
No engine source, build or pin is changed.

Independent references solve `C*dH/dt=-S*H`. A C-weighted symmetric eigenoperator
gives the continuous exponential; separate backward-Euler linear solves use each
actual native interval. Duration is four inverse fastest-mode rates, approximately
0.0381 s (full fit) and 0.0872 s (split). These are synthetic diffusion controls,
not rainfall histories. Native endpoint edge flows also close each physical
nodal-storage ledger, and weighted head energy is checked for decay.

```sh
OPENBLAS_NUM_THREADS=1 python3 -m validation.a1_element_transient \
  --registration /path/to/registration.json \
  --output /path/to/new/closed-pulses
```

All six pass implementation, conservation, energy and time-refinement checks:

- Native/BE head error ≤1.59e-12 m.
- Global/local mass residual ≤3.56e-15/1.94e-15 m³.
- Flow-law error ≤3.47e-18 m³/day; conductivity drift and energy increases are zero.
- Refinement ratios 1.967–1.991; finest continuous-head error ≤3.66e-8 m.

The native maximum-principle gate **fails**, consistently with the source
operator. Finest lower-bound undershoots are 2.430e-6/4.318e-6 m for full/split,
well above their time errors. They are retained without clipping. Energy decay
and implementation agreement do not establish spatial monotonicity or physical
validation; `ready_for_native_forward` stays false.

Three renderer/profile tests and two exact legacy derivative-profile comparisons
pass. Default model/template/initial inputs remain byte-identical after adding
custom initial heads and the explicit pinned branch.

The first native trajectory completed but two postprocessing defects were caught:
a continuous-error key was incorrectly treated as a per-case limit, and a NumPy
boolean failed strict JSON export. Both are fixed without changing equations or
criteria. Original code/raw files remain. An exact-input replay guard checks
model, template and physical initial state before re-auditing that first output;
only the remaining five solves were run. Six actual native solves produced the
final six records, with no repeated broad suite. Declared initial values replace
native time-zero placeholders only in the audited result; raw files remain intact.

Next are independent nonlocal unsaturated element Full derivatives and bounded
unsaturated/boundary-coupled controls. Source material/extremum, sensor/refinement,
actual-history and physical/FS gates remain. No app/pin/manuscript promotion.

Evidence: Dropbox `Progress/26_A1_Element_Closed_Transient_2026-12-20`.

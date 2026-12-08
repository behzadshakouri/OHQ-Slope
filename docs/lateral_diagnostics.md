# Lateral-flow and continuation diagnostics

These offline controls reuse native OHQ and JSON components. They do not patch
the pinned kernel or change the app's default physical model.

For an observation-only replay, use `validation.geostudio_fixed_mesh` with
`--horizontal 1 --vertical 1 --observe-lateral-flows` and a new output path.
Grid, duration and maximum step must match the completed connected source.
The native result retains accepted-step lateral rates in m³/day, with source
and target cell indices and physical heights. Positive flow goes from the left
source to the right target. `validation.lateral_flow.integrate_lateral` uses
right-endpoint rates and elapsed hours/24, matching the pinned backward-Euler
balance and endpoint observation timestamps. Initial rate placeholders are
excluded. Verify state replay and local cumulative budgets before interpreting
rates; sampling another engine's output may require different conventions.

`--lateral-conductivity arithmetic` is a separate constitutive face-averaging
control. It loads `components/lateral_diagnostics.json` and uses adjacent cell
conductivities averaged as in the existing vertical connector. The stock
horizontal connector instead evaluates conductivity at the maximum adjacent
effective saturation. Defaults retain the stock rule. This diagnostic preserves
the source geometry, duration, step and boundaries; it cannot be combined with
spatial/time changes or isolation. It may include flow observations. No rule
is selected by best fit to archived reference curves. Interpretation still
requires temporal, spatial and physical validation.

For a bounded continuation, run:

```sh
python3 -m validation.native_restart /path/to/completed-prefix.json \
  /path/to/full-forcing-case.json --until-hours 4.5 \
  --output /path/to/new-tail.json
```

This explicit offline tool supports the reviewed, zero-surface-storage,
unrouted two-metre staircase with stock lateral connections. It copies exact
saved per-cell theta, checks recovery of source pressure/storage, shifts the
original rainfall schedule, and resets passive collectors for addition across
the seam. The tail's time origin is local; its receipt records global bounds.
The original scalar `initial_theta` in the material spec is not the restarted
field: the result retains all `initial_cell_specs` explicitly.

Native evolution can produce compressed theta above theta_sat, although the
stock initial-theta criterion forbids starting there. The saved-state initializer
writes a clone of the pinned Soil definition with only the admissibility
criterion widened to `theta_res<theta<1`. Equations and parameters remain
unchanged, source water is never clipped, and native verification remains on.
The derived template is retained with the model. Default grids do not load it.

Validate a continuation against a completed uninterrupted same-step run before
using it for time-step inference. Add the original cumulative collectors to tail
ledgers and check full-event rain/storage/discharge. A segmented success does
not relabel an earlier failed uninterrupted solve or demonstrate uninterrupted
runtime performance. Every segment retains the existing 900-second native cap.
Existing output paths are preserved.

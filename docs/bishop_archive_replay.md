# Saved Bishop slice replay

Replay a converged homogeneous GeoStudio Simplified Bishop analysis using its
actual slice widths, weights, basal angles, effective cohesion and signed basal
pressures. This isolates the stability implementation from pressure transfer,
remeshing and changes in weight conventions. No native simulation is rerun.

```sh
python3 -m validation.geostudio_bishop_replay /path/to/archive.gsz \
  --analysis 'Saved analysis name' --slip 1 --output results/bishop-replay.json
```

The reader selects the saved analysis XML, requires Bishop, and reads the saved
elapsed times from its time-increment definition (including zero). It requires
one numbered state per saved time and ordered, unique slice IDs. Friction and
suction friction must be homogeneous and unambiguous in the snapshot. Positive
pore-air pressure and external loads are unsupported; magnitudes at most 1e-10
in exported units are treated as numerical roundoff. This tolerance is recorded
and is not a physical load model. The negative native `BotAlphaX` convention is
converted to positive downslope angle. Exported effective cohesion is used
without substituting suction strength for it; suction follows the constant
phi-b law and is checked against the saved slice strength.

The command rejects nonfinite, nonpositive and 999 FS values, unsupported loads,
missing states/slices, and disagreement of the native slice moment ledger with
saved FS beyond 0.1%. This ledger check is bookkeeping, not a universal scientific
acceptance criterion. Source/archive identities, pointwise FS differences,
RMSE and maximum relative difference are recorded. On failure the output is
explicitly failed rather than retaining stale successful results.

Agreement is an implementation check conditional on the supplied slice inputs.
It does not establish matching circular search geometry, convergence of a seepage
model, physical validation, or adequacy of uncertainty distributions. In
particular, a water-content-dependent slice-weight replay is distinct from an
otherwise similar run with prescribed fixed unit weight. A converged archive
can be useful for this check before those broader case assumptions are aligned.

Run `python3 -m unittest discover -s tests -p test_bishop_archive_replay.py`
for a closed-form single-slice check and explicit rejection of failed solver,
unsupported-load, method and suction cases.

## Pressure-source control on the native slices

```sh
python3 -m validation.geostudio_slice_transfer /path/to/archive.gsz \
  results/coarse.json results/fine.json --analysis 'Saved analysis name' \
  --output results/slice-pressure-transfer.json
```

This companion first validates the native slice replay, then samples the archived
parent seepage mesh and completed OHQ fields at each exported `(X,Y)` slice base.
It retains the actual geometry, strength and weight **at each time** while
changing pressure only. The archived-field control uses the standard
`Transient Seepage` parent; use only archives where that is the correct parent.
The OHQ results must declare completed state and passed balance/ledger checks.
Saved times must match explicitly: there is no implicit time resampling.
Spatial mapping uses the existing archived linear/bilinear element interpolation
and OHQ cell-centre interpolation with constant half-cell boundary extension;
outside-domain points are rejected. Water unit weight is 9.807 kN/m³.

Outputs contain every replacement pressure and the FS difference relative to
the same-input native-slice replay. This separates pressure-source sensitivity
from the small saved-FS versus replay difference. Changing pressure does not
recompute water-content-dependent weights: their original per-time values are
intentionally held fixed. This is a one-factor control, not a self-consistent
new material/flow simulation or a minimum-slip-surface search. Keep the original
independently sliced/fixed-unit-weight benchmark separate.

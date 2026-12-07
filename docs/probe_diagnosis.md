# Saved-field probe diagnostics

`validation.probe_diagnosis` inspects completed native fields without running
OHQ or changing the production mapper. `probe_stencil(run, x, z)` applies
`hydrology.native_grid.sample_at_probe` to one-hot cell fields to recover its
linear weights. It uses the default cell-centre bounds without half-cell
boundary extension. The result records cell indices, centres, weights and a
geometry identity; `mapped_history` rejects reuse on a different grid.

Replay stored probe heads before interpreting a stencil. Weight recovery is an
identification of the production operator, not independent validation of flow
physics. Applying the same weights to `theta` is a diagnostic field mapping.
`first_upward_bracket` retains the saved-time bracket for a specified threshold,
including initially-above and not-reached outcomes; it does not claim timing
precision between saved outputs.

`vertical_projection(fine, coarse)` averages aligned groups of equal-volume
fine cells onto parent cells with the same horizontal edges and terraces.
It averages pressure and moisture separately, so their projected pair need
not obey the constitutive law. It preserves volume-integrated moisture on this
fixed geometry but returns no native status, flux or storage ledger. It is a
derived mapping field, not a new simulation or an exact reference.

For an actual coarse mapped head A, projected fine field under the coarse
mapper B, and original fine mapped head C, retain the signed bridge
`C − A = (B − A) + (C − B)` at each time. The first term is the remaining field
difference under this projection; the second is the projection-plus-mapping
change on one frozen field. Terms depend on the declared projection, and their
individual maxima or RMSE do not add. Do not interpret this as a unique causal
split of solver and sensor error, or choose a mapping to optimize agreement.

Run `python3 -m unittest discover -s tests -p test_probe_diagnosis.py -v`.
Tests cover known affine weights, exact-centre probes, source immutability,
invalid/stale geometry and times, affine pressure projection, integrated
moisture preservation and explicit threshold brackets.

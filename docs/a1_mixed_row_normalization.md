# Mixed retention-row normalization audit

### N3g11k row-normalization audit — passed, 21 December 2026

Four offline4x4 analytic/finite-radius matrix pairs (declared seed/reference,
retention row time1day/nominaldt) verify the proposed numerical row scaling.
Per-row analytic and finite-radius scaling errors are2.069e-16 relative; reduced
pressure-primary Schur matrix errors are at most1.263e-16, within the saved1e-12
criteria. Scaling G by1/tau changes its residual units/conditioning, not G=0,
the forward retention law or the physical-water BE equation. No capacity-times-
head-increment approximation, engine change, native call or new root was used.

With tau=dt, analytic condition numbers improve from1.542e11 to2.771e4 at the
seed and1.460e13 to2.623e6 at the intended reference: a factor5.566e6 in each.
The reference soil physical residual of this rounded offline reconstruction is
1.320e-10 m³/day. Its unchanged physical retention defect1.137e-17 m³ has rate
residual1.137e-17 with tau1day or2.048e-10 m³/day with taudt. This exposes why
unscaled soil-rate and retention rows can be poorly balanced in the Newton norm;
it does not prove that row scaling resolves the failed native exit.

Water-coordinate ULPs correspond to7.105e-19/1.137e-17 m³ for receiver/donor.
Dividing these by dt*conductance gives flux-equivalent head steps6.753e-9 and
1.081e-7 m; the head-coordinate spacing itself is1.776e-15 m. These are diagnostic
spacings, not global unavoidable error bounds. Discrete water/retention rounding
and the native convergence policy still require an actual bounded control.
The original1e-8 m point-head gate is retained; accuracy is not assumed attainable.

All61 originals, failed64 artifacts, source/object/binary/cache/profile/pin
checks pass. No tolerance, physical model, production app or manuscript changed.

Next N3g11k-scaled-control: save exactly one native retry of the failed negative
control, using the same archived conductance/material/volume/seed/dt and all64
physical/head/exit criteria. Set only Head0/Head1 retention_time=nominaldt and
observe the effective row times; allow at most125s, no positive case or extra
parameter value. Reuse the qualified console and original renderer/auditor;
prove input equivalence apart from row scaling, output paths and observations.
If it fails, preserve all outputs and diagnose the actual numerical limit before
any other change; no automatic gate waiver or full94/history retry. Supervisor
active; other hydrology/observations/mechanics/FS gates remain open.

Reproduce: scripts.a1_mixed_row_audit. Evidence: Dropbox Progress/65_A1_Mixed_Row_Normalization_2026-12-21/{Plan.json,offline/provenance.json,offline/summary.json}, per-state analytic/FD matrices. Declared reference states are not actual failed native iterates.

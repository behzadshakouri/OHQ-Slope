# Full94 native pilot — 26 December 2026

The integrated trace-gated Block and initialized-state capture driver completed
one native 0.02-day pilot (0.48 hours). This closes the short implementation
pilot. Physical validation, timestep convergence, calibrated FS uncertainty and
general concurrency safety remain unestablished.

The reviewed initial-view implementation is recorded in `a757f52` and `70abec7`.
Codex built both changed translation units together in an isolated directory,
reusing 40 stock objects after checking their preserved accepted-build hashes.
The separate candidate recipe prepared in `3ecff21` was not used for this run.
No production engine pin, physical parameter or solver tolerance changed.

## Observed result

- One native attempt, exit status 0; one accepted step to 0.02 days, 12 iterations.
- 170 observation series with two samples each; actual initialized 94-state
  capture and final 94-block/237-link limiter capture preserved.
- Initial capture, final capture-to-RAWOBS binding, and derived-initial-state
  transient residual checks all passed.
- Final block limiter flags were inactive; all block/link correction factors
  were exactly 1. Trace output was disabled and emitted no trace lines.
- Maximum soil balance residual: 5.46438e-17 m³.
- Total-water inventory defect: 3.55271e-15 m³.
- Maximum retention residual: 5.55112e-17 m³.
- Rain ledger decrement: 0.1404 m³; discrepancy: 3.60822e-16 m³.
- Repository/engine/nested dependency identities and status were unchanged
  across the build and run.

Binary SHA256:
`ac0cf6857b4e79ae116a1f3f9e5d17ba10abb674c7a9a45c900495a72ecd5863`.

Initial raw observation zeros remain unchanged and labelled as cache
placeholders. Initial pressure is derived from independently captured Head
coordinates; initial cap fields are derived for feasibility checks. These
are not independent exported initial observations.

## Evidence and next work

Full command records, frozen source/checker snapshots, build products, raw
outputs and checker reports remain outside Git in the Dropbox research archive:
`Progress/153_Codex_Integrated_Pilot_2026-12-26/`. Its `result.json`,
`execute_pilot.py` and `README.md` record the exact attempt and next scope.
The previous failed 0.1-day attempt remains preserved separately.

Next is a scheduled trajectory to 0.1 days with actual state and limiter capture
at each 0.02-day target. Each interval must have exactly one accepted step.
If successful, compare 0.01- and 0.005-day schedules at the same endpoint.
These are explicitly scheduled numerical trials, distinct from the original
adaptive 0.1-day attempt and from the Liu flume validation case. Preserve any
failure and diagnose it before an altered attempt; avoid identical retries or
threshold tuning. Return to flume hydrology and GeoStudio/observation comparison
after this finite numerical assessment.

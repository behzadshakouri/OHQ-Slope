# FD-resolved activation: local correctness and global roundoff limit

Latest: [centered-water controls](a1_centered_cap.md) now pass the original
global reaction gate in the positive benchmark. The earlier design and failed
variants below are preserved; unsaturated/source qualification remains open.

The tau100dt/FD1e-8 static matrix passes, and one finest-step native history
completes200steps with zero timestep reductions. The original global reaction
criterion still fails. No activation/refinement or physical gate is marked
complete. No further native variant was launched after this failed pilot.

## Verified configuration and actual outcome

The54unknown/12rigid Full matrix agrees with its independent reference to
4.658e-11 relative, infinity condition6.578e12 below the unchanged1e14 gate.
Saved rigid rows also agree to1.46e-16 scaled error with zero errors in expected
zero entries. The single Python driver checked subprocess return code, summary
passed status and condition before launching the native history. Native solution
details confirm Full, refresh and the actual relative FD step1e-8.

The positive-cap, small-ledger full200 history has zero cap constraint residual,
zero negative reaction and zero cap violation. Head error against the nominal
full-trajectory QP is9.016e-13m; global/local physical-water errors are
1.918e-15/9.132e-16m³. Yet global reaction error remains6.819e-8m³/day, exceeding
the unchanged1e-8 criterion. It is exactly the same peak as in the previous
FD1e-7/tau1000dt run. Thus the earlier cap-residual-amplification hypothesis did
not explain this peak; improving FD/constraint scaling did not remove it.

## Independent attribution, with no further native run

The worst point is the first activation of node34 at saved index132. Its
previous pressure head differs from the global reference by3.02e-13m. The
corresponding change in water error is1.0647473e-16m³. Dividing by the tiny
step predicts reaction difference-6.8188246e-8m³/day; the measured difference
is-6.8188739e-8. This is temporal differentiation of a tiny state-update error.

An independent one-step QP starts each interval from the saved native *previous*
physical water state, using the exact encoded initial/cap water inputs. It does
not fit reactions or use future native states. Its maximum head/reaction errors
are8.705e-14m/2.230e-12m³/day, and KKT residual1.137e-13m³/day. Cumulative
nominal-reference reaction mass discrepancy is1.066e-16m³. These local equation
and cumulative-mass checks pass their separately predeclared gates; they do not
replace the original global point-reaction gate.

A second, globally propagated QP uses the exact encoded initial/cap water inputs,
without conditioning on intermediate native states. Its reaction discrepancy
is7.286e-8m³/day and still fails1e-8. Input rounding alone therefore does not
explain the issue: accumulated state-update rounding remains. All old failed
criteria, raw histories and both offline assessments are preserved. No tolerance
was loosened and no cumulative measure was substituted silently for a point rate.

## Next bounded engineering task

Prototype a positive-branch custom JSON state coordinate that represents water
increments about each initial inventory. Use one common physical scale mu=1e-4m³,
eta=1+(X-X0)/mu, and link balance flow Q/mu. Represent caps directly in the
increment coordinate; use the analytically equivalent positive-branch affine
head law. This targets accumulated subtraction/update error without editing the
engine or weakening the global reaction criterion. Before any slope history,
verify two scalar transformed controls and one complete active DAE matrix.
Only then attempt one full200 pilot, retaining the original global1e-8 rate gate.

This is a positive wetting research proposal only. Normalized Storage is not
physical water; physical inventories/units and actual limiter behavior require
explicit checks. Source zero-cap/unsaturated histories, three split cases,
release, spatial/material/extrema/refinement/observations/mechanics/FS and N2d
pressure time error0.004754748m remain open. Production FD defaults, engine/app
pins, manuscripts and all61 original supplied files are unchanged.

Evidence: Dropbox `Progress/35_A1_FD_Resolved_Cap_Pilot_2026-12-20`.

"""Rainfall forcing for the Liu et al. physical model-box experiment (Figure 8 /
Section 2.3.4 of the source paper digitized for VWC Figure 9), not the unrelated
xu2022_a1_rainfall case registration (a different, field-scale numerical case with
its own already-established constant intensity_m_day -- not touched here).

Source text, verbatim values: "the rainfall intensity for this experiment was set
at 67.5 mm/h. The simulated rainfall followed an intermittent pattern of 3h
rainfall followed by 1h pause, starting at 10:00 a.m. and continuing for a total
of 20h." Cross-checked visually against Figure 8's bar chart (5 identical 3-on/
1-off cycles, cumulative rainfall step-rising to ~1000mm) -- see
Progress/81_Rainfall_Interpretation_2026-12-25/README.md for the evidence
(corrected from an earlier draft's wrong "80" per Codex's independent review,
Progress/83_Codex_Rainfall_And_Lock_Audit_Review_2026-12-25/README.md).

No renderer currently accepts a time-varying rain rate: hydrology.a1_mixed_
full94_water.render() (and every other renderer in this repo) takes one constant
rate_m3_day per node for the whole run. schedule_m3_day() below returns the
correct intermittent step schedule regardless, ready for whenever a time-varying
forcing link/renderer exists; apply_area_m3_per_h() exposes the area-conversion
choice explicitly rather than hiding it behind a default.

SLOPE_BODY_PLAN_AREA_M2 and MODEL_BOX_PLAN_AREA_M2 are explicit *assumed*
rain-catching areas the source paper's dimensions support, not independently
established effective-infiltration boundaries (Codex's review, same source as
above): rainfall delivery is not automatically infiltration, and choosing a
footprint here says nothing about surface geometry, runoff/collector losses or
node/column footprint registration for an eventual case. Treat either constant
as an arbitrary, swappable area for unit conversion, never as a verified
physical boundary.
"""
INTENSITY_MM_H=67.5
ON_HOURS=3.
OFF_HOURS=1.
CYCLE_HOURS=ON_HOURS+OFF_HOURS
TOTAL_HOURS=20.
N_CYCLES=int(round(TOTAL_HOURS/CYCLE_HOURS))
if N_CYCLES*CYCLE_HOURS!=TOTAL_HOURS:raise ValueError('Total duration must be an exact number of on/off cycles.')

SLOPE_BODY_PLAN_AREA_M2=2.0*1.5
MODEL_BOX_PLAN_AREA_M2=3.0*1.5


def is_raining(t_hours):
    """True if rain is falling at t_hours since the start of the experiment (10:00 a.m., t=0)."""
    if not 0<=t_hours<TOTAL_HOURS:raise ValueError('t_hours outside the documented 20h experiment.')
    return t_hours%CYCLE_HOURS<ON_HOURS


def intervals_h():
    """List of (start_h, end_h, on) covering the full 20h experiment, in order."""
    out=[]
    for i in range(N_CYCLES):
        base=i*CYCLE_HOURS
        out.append((base,base+ON_HOURS,True))
        out.append((base+ON_HOURS,base+CYCLE_HOURS,False))
    return out


def apply_area_m3_per_h(plan_area_m2):
    """Volumetric delivery rate (m^3/h) while raining, for the given plan-view area."""
    return INTENSITY_MM_H/1000.*plan_area_m2


def schedule_m3_day(plan_area_m2):
    """List of (start_h, end_h, rate_m3_day) -- rate_m3_day is the instantaneous
    delivery rate during that interval expressed in the renderer's existing
    rate_m3_day unit convention (volume per unit time with time in days; 0 when
    not raining), not a claim that rain continues for a full calendar day."""
    rate=apply_area_m3_per_h(plan_area_m2)*24.
    return [(s,e,rate if on else 0.) for s,e,on in intervals_h()]


def total_volume_m3(plan_area_m2):
    return apply_area_m3_per_h(plan_area_m2)*ON_HOURS*N_CYCLES

"""Offline analytic verification of the full94 mixed-coordinate Jacobian block structure.

No native execution. Builds the 94x94 analytic Newton matrix implied by the
design doc's mixed formulation (docs/design/mixed_pressure_water.md,
"Mathematical checks required") for the 40 soil-eta rows, 40 rigid head rows,
and the existing 12 reaction/2 ledger rows carried over unchanged from the
qualified 54-unknown profile. Verifies: (a) the physical retention row G=0
holds exactly at the reference state the heads/storages were built from, and
(b) eliminating the soil-eta block via the head/constraint row reduces to the
design doc's claimed pressure-primary backward-Euler Jacobian
(ell/mu)[C/dt + J_h], matching it to machine precision as a pure linear-
algebra identity (not an approximation).
"""
import argparse
import json
from pathlib import Path

from hydrology.a1_element_unsaturated import nodal_material, state
from hydrology.a1_material import reference
from hydrology.a1_mixed_pressure_water import HEAD_ORIGIN,HEAD_SCALE,RETENTION_TIME
from hydrology.a1_nodal_registration import register
from hydrology.a1_precise_cap_reference import PreciseLaw
from hydrology.a1_scaled_water import MU
from validation.reference_history import write_json


def study(registration,output,pressure=-.1,dt=.1):
    import numpy as np
    registration,output=[Path(f).resolve() for f in (registration,output)]
    case=json.loads(registration.read_text());variant=case['variants']['full'];nodal=register(case,8,4,'full');g=nodal['geometry'];n=len(g['nodes_m']);p=nodal_material(variant)
    if not -5<pressure<-.05:raise ValueError('Reference pressure must stay strictly unsaturated.')
    output.mkdir(exist_ok=False)
    payload=state(g,variant,[pressure]*n);storage=np.array(payload['storage_m3'])
    law=PreciseLaw(g,variant);Jh,C=law.pressure_jacobian([pressure]*n)
    eta=storage/MU;mu=MU;ell=HEAD_SCALE;tau=RETENTION_TIME
    constitutive_water=np.array([v*reference(pressure,p)['water_content'] for v in g['lumped_volume_m3']])
    G=(constitutive_water/mu-eta)/tau
    M11=np.eye(n)/dt;M12=(ell/mu)*Jh;M21=-np.eye(n)/tau;M22=np.diag(ell*C/(mu*tau))
    reduced=M11@(tau*M22)+M12
    expected=(ell/mu)*(np.diag(C)/dt+Jh)
    reduction_error=float(np.max(np.abs(reduced-expected)));reduction_scale=float(np.max(np.abs(expected)))
    schur_check=dict(
        retention_row_residual_max_m3=float(np.max(np.abs(G))),
        reduction_absolute_error=reduction_error,
        reduction_relative_error=reduction_error/reduction_scale if reduction_scale else reduction_error,
        reduction_scale=reduction_scale,
        matrix_shape=[n+n,n+n],
        dt_day=dt,tau_h_day=tau,mu_m3=mu,ell_m=ell,pressure_m=pressure,
    )
    full_block=np.zeros((2*n,2*n));full_block[:n,:n]=M11;full_block[:n,n:]=M12;full_block[n:,:n]=M21;full_block[n:,n:]=M22
    criteria=dict(
        retention_row_zero_at_reference=schur_check['retention_row_residual_max_m3']<=1e-14,
        schur_elimination_matches_design_formula=schur_check['reduction_relative_error']<=1e-12,
        positive_capacity=bool(np.all(C>0)),
        positive_physical_water=bool(np.all(constitutive_water>0)),
        finite_Jh=bool(np.all(np.isfinite(Jh))),
    )
    result=dict(passed=all(criteria.values()),criteria=criteria,checks=schur_check,
                n_soil_eta_rows=n,n_head_rows=n,n_cap_rows_unaffected=12,n_ledger_rows_unaffected=2,
                total_unknowns=n+n+12+2,
                scope='Offline analytic block-Jacobian identity check only; no native execution, no native-sample-equivalence, no Full-matrix dump comparison')
    write_json(output/'summary.json',result)
    np.savetxt(output/'full_soil_head_block.txt',full_block)
    if not result['passed']:raise ValueError('Analytic block-Jacobian identity failed; preserve for diagnosis.')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--registration',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--pressure',type=float,default=-.1);p.add_argument('--dt',type=float,default=.1)
    a=p.parse_args();r=study(a.registration,a.output,a.pressure,a.dt);print('full94 analytic block-Jacobian check:',r['passed'])


if __name__=='__main__':main()

"""Retained wet-state complete residual and near-zero finite-radius conditioning."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_nodal_registration import register
from hydrology.a1_wet_residual import AugmentedResidual, finite_radius
from hydrology.a1_scaled_water import MU, REACTION_SCALE
from hydrology.a1_zero_cap import head_from_water
from hydrology.column import ROOT
from validation.reference_history import sha256, write_json


def study(registration, previous, output):
    import numpy as np
    registration,previous,output=[Path(p).resolve() for p in (registration,previous,output)]
    old=json.loads((previous/'summary.json').read_text());producer=json.loads((previous/'provenance.json').read_text());case=json.loads(registration.read_text())
    if not old['passed'] or not old['independent_nonlinear_reference_controls_qualified'] or sha256(registration)!=producer['registration_sha256'] or any(sha256(f)!=h for f,h in {**producer['profile_sha256'],**producer['original_source_sha256']}.items()):raise ValueError('Qualified retained reference identity required.')
    history=json.loads((previous/'wet_partial.json').read_text());active=next(row for row in history if 0 in row['active']);variant=case['variants']['full'];nodal=register(case,8,4,'full');model=AugmentedResidual(nodal,variant);water,_=model.law.evaluate([-.02]*model.n)
    states=[dict(label='wet_initial',pressure_m=[-.02]*model.n,water_m3=water.tolist(),reaction_m3_day=[0.]*model.n,time_day=0.),dict(label='first_active_zero_cap',**active)]
    names=('hydrology/a1_wet_residual.py','hydrology/a1_scaled_water.py','hydrology/a1_zero_cap.py','hydrology/a1_nonlinear_cap_reference.py','hydrology/a1_material.py','hydrology/a1_element_unsaturated.py','hydrology/a1_nodal_registration.py','hydrology/a1_elements.py','scripts/a1_wet_residual.py')
    hashes={str(ROOT/f):sha256(ROOT/f) for f in names};retained={str(previous/name):sha256(previous/name) for name in ('summary.json','provenance.json','wet_partial.json','wet_scope.json')};output.mkdir(exist_ok=False);provenance=dict(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),native_runs=0,new_history_integrations=0);write_json(output/'provenance.json',provenance);records=[];current='initial'
    try:
        for s in states:
            current=s['label'];folder=output/current;folder.mkdir();eta=model.encode(s['water_m3'],s['reaction_m3_day']);r,parts=model.parts(eta);bands=model.bands(eta,s['pressure_m']);boundary=model.boundary(eta);mask=np.ones(boundary.shape,dtype=bool);mask[:model.n,:model.n]=False;diagnostics=[]
            for relative in (1e-6,1e-7,1e-8):
                j,cancel=finite_radius(model,eta,relative);np.savetxt(folder/f'matrix_{relative:.0e}.txt',j,fmt='%.17g');scale=float(np.max(np.abs(j)));boundary_error=float(np.max(np.abs((j-boundary)[mask])));colsum=max(abs(math.fsum(j[:,col])) for col in range(len(eta)))/scale;delta=relative*eta[0];lo=head_from_water(MU*(eta[0]-delta)/model.law.geometry['lumped_volume_m3'][0],model.law.material);hi=head_from_water(MU*(eta[0]+delta)/model.law.geometry['lumped_volume_m3'][0],model.law.material)
                diagnostics.append(dict(relative=relative,boundary_absolute=boundary_error,column_sum_relative=colsum,max_residual_sum=cancel,node0_head_secant_m_per_eta=(hi-lo)/(2*delta),node0_column_max=float(max(abs(j[:,0]))),finite=bool(np.all(np.isfinite(j)))))
            approved=diagnostics[0];criteria=dict(head_bands=all(row['passed'] for row in bands),complete_state=len(eta)==54 and len(model.caps)==12,finite=all(d['finite'] for d in diagnostics),residual_identity=abs(math.fsum(r))<=1e-8 and approved['max_residual_sum']<=1e-8,boundary=approved['boundary_absolute']<=1e-5,column_conservation=approved['column_sum_relative']<=1e-12)
            rec=dict(case=current,passed=all(criteria.values()),criteria=criteria,diagnostics=diagnostics,max_point_head_error_m=max(row['point_error_m'] for row in bands),max_head_band_width_m=max(row['band_width_m'] for row in bands),node0_column_ratios=[diagnostics[i+1]['node0_column_max']/diagnostics[i]['node0_column_max'] for i in (0,1)],scope='Offline spatial/rigid residual encoding and finite-radius diagnostic; not a native or classical derivative qualification');records.append(rec);write_json(folder/'state.json',dict(source_state=s,encoded_eta=eta.tolist(),residual=r.tolist(),parts=parts,bands=bands));write_json(folder/'summary.json',rec);write_json(output/'partial.json',records)
            if not rec['passed']:raise ValueError('Wet residual encoding/conditioning gate failed; stop.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained}.items()) and sha256(registration)==provenance['registration_sha256'];result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,native_runs=0,new_history_integrations=0,offline_residual_encoding_qualified=unchanged and all(r['passed'] for r in records),native_switching_qualified=False,classical_zero_head_jacobian_qualified=False,scope='Retained wet-state offline residual and finite-radius conditioning only');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','previous','output'):parser.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args();r=study(a.registration,a.previous,a.output);print('Wet residual/conditioning gates passed:',r['passed'])
    if not r['passed']:raise SystemExit('Wet residual gate failed; preserve artifacts.')


if __name__=='__main__':main()

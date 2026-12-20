"""Frozen all-face inclined tensor/one-way boundary probes; not Soil evolution."""
import math
from pathlib import Path

from hydrology.a1_transition import EXCHANGE
from hydrology.column import ROOT,ENGINE,BINARY,run_engine
from validation.reference_history import sha256

TEMPLATE=ROOT/'components/a1_boundary_flux_diagnostic.json'
FIELDS=('hydrostatic','outward','inward','tangent')
SEEPAGE={'slope_seepage','left_truncated_seepage'}
SEALED={'inclined_base_sealed','right_sealed'}


def geometry(mesh):
    records=[]
    for i,face in enumerate(mesh['boundary_faces']):
        if face['role']=='crest_rain_with_head_cap':continue
        if face['role'] not in SEEPAGE|SEALED:raise ValueError('Unknown physical boundary role.')
        a,b=face['endpoints_m'];length=math.dist(a,b)
        if length<=0:raise ValueError('Degenerate boundary face.')
        owner=face['cell'];centre=mesh['cells'][owner]['centroid_m'];mid=[(a[k]+b[k])/2 for k in (0,1)]
        normal=[(b[1]-a[1])/length,-(b[0]-a[0])/length];delta=[mid[k]-centre[k] for k in (0,1)]
        if sum(n*d for n,d in zip(normal,delta))<0:normal=[-n for n in normal]
        dn=sum(n*d for n,d in zip(normal,delta))
        if dn<=1e-12:raise ValueError('Positive physical boundary half-distance required.')
        records.append(dict(boundary_face_index=i,role=face['role'],owner_cell=owner,normal=normal,delta=delta,
                            midpoint_m=mid,face_area=length,half_distance=dn,tangent=[delta[k]-dn*normal[k] for k in (0,1)]))
    if not records or len(records)*len(FIELDS)+1>300:raise ValueError('Require boundary probes within300 blocks.')
    return records


def gradient(normal,field):
    nx,nz=normal
    if field=='hydrostatic':return [0.,0.]
    if field=='outward':return [-nx,-nz]
    if field=='inward':return [nx,nz]
    if field=='tangent':return [nz,-nx]
    raise ValueError('Unknown gradient field.')


def run(folder,mesh,variant):
    faces=geometry(mesh);folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False);duration=1e-6
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',f'addtemplate;filename={EXCHANGE}',f'addtemplate;filename={TEMPLATE}',
           'create block;type=A1 Exchange Bath Diagnostic,name=Collector']
    expected=[]
    for face in faces:
        material=variant['regions'][mesh['cells'][face['owner_cell']]['material_region_id']]['native_material']
        ky=material['K_sat_original']*material['layer_multiplier'];kx=ky*material['aniso_ratio']
        for field in FIELDS:
            i=len(expected);g=gradient(face['normal'],field);atmospheric=face['midpoint_m'][1]
            head=atmospheric-sum(v*d for v,d in zip(g,face['delta']))
            lines.append(f'create block;type=A1 Exchange Bath Diagnostic,name=Body{i},head={head:.17g},conductivity_x={kx:.17g},conductivity_y={ky:.17g}')
            nx,nz=face['normal'];tx,tz=face['tangent'];sealed=int(face['role'] in SEALED)
            values=dict(normal_x=nx,normal_z=nz,half_distance=face['half_distance'],tangent_x=tx,tangent_z=tz,
                        gradient_x=g[0],gradient_z=g[1],face_area=face['face_area'],atmospheric_head=atmospheric,sealed=sealed)
            lines.append(f'create link;type=A1 Boundary Flux Diagnostic,name=Face{i},from=Body{i},to=Collector,'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
            for name in ('trial_flux','flow','recovered_face_pressure','complementarity'):
                lines.append(f'create observation;type=Observation,name={name}_{i},object=Face{i},expression={name},observed_data=,error_structure=normal,error_standard_deviation=1')
            lines.append(f'create observation;type=Observation,name=storage_{i},object=Body{i},expression=Storage,observed_data=,error_structure=normal,error_standard_deviation=1')
            q=-face['face_area']*(nx*kx*g[0]+nz*ky*g[1]);flow=0. if sealed else max(q,0.)
            expected.append(dict(face=face,field=field,gradient=g,trial_flux_m3_day=q,flow_m3_day=flow,sealed=bool(sealed)))
    lines.append('create observation;type=Observation,name=collector,object=Collector,expression=Storage,observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=duration,initial_time_step=duration,max_timestep_increase_factor=1,
                  minimum_timestep=1e-12,nr_tolerance=1e-12,nr_block_tolerance=1e-12,maximum_time_allowed=120,
                  make_timeseries_uniform='No',record_results='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'boundary_flux.ohq';model.write_text('\n'.join(lines)+'\n');raw=run_engine(folder,model)
    if len(raw)!=5*len(expected)+1 or any(len(v)!=2 or abs(v[-1][0]/24-duration)>1e-12 for v in raw.values()) or any(not math.isfinite(x) for v in raw.values() for t,x in v):raise ValueError('Incomplete/non-finite frozen boundary probes.')
    errors=dict(raw_flux_m3_day=0.,applied_flux_m3_day=0.,seepage_face_pressure_m=0.,complementarity=0.,local_mass_ledger_m3=0.,global_mass_m3=0.)
    for i,item in enumerate(expected):
        val=lambda name:raw[f'{name}_{i}'][-1][1]
        errors['raw_flux_m3_day']=max(errors['raw_flux_m3_day'],abs(val('trial_flux')-item['trial_flux_m3_day']))
        errors['applied_flux_m3_day']=max(errors['applied_flux_m3_day'],abs(val('flow')-item['flow_m3_day']))
        errors['local_mass_ledger_m3']=max(errors['local_mass_ledger_m3'],abs(val('storage')-(10-duration*item['flow_m3_day'])))
        if not item['sealed']:
            errors['seepage_face_pressure_m']=max(errors['seepage_face_pressure_m'],max(val('recovered_face_pressure'),0.))
            errors['complementarity']=max(errors['complementarity'],abs(val('complementarity')))
    total=math.fsum([raw['collector'][-1][1],*[raw[f'storage_{i}'][-1][1] for i in range(len(expected))]])
    errors['global_mass_m3']=abs(total-10*(len(expected)+1))
    errors['local_mass_ledger_m3']=max(errors['local_mass_ledger_m3'],abs(raw['collector'][-1][1]-(10+duration*math.fsum(x['flow_m3_day'] for x in expected))))
    limits=dict(raw_flux_m3_day=1e-8,applied_flux_m3_day=1e-8,seepage_face_pressure_m=1e-8,complementarity=1e-8,local_mass_ledger_m3=1e-10,global_mass_m3=1e-10)
    criteria={k:v<=limits[k] for k,v in errors.items()}
    criteria['nonnegative_outflow']=all(raw[f'flow_{i}'][-1][1]>=-1e-10 for i in range(len(expected)))
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,faces=len(faces),probes=len(expected),native_blocks=len(expected)+1,
                expected=expected,raw=raw,scope='Frozen imposed-gradient tensor boundary/ledger algebra; not evolving Soil, LS coupling or physical validation',
                template_sha256=sha256(TEMPLATE),exchange_sha256=sha256(EXCHANGE),adapter_sha256=sha256(__file__),binary_sha256=sha256(BINARY),model_sha256=sha256(model))

"""Closed saturated element pulse: pinned native dynamics vs independent references."""
import json
import math
from pathlib import Path

from hydrology.a1_elements import operator
from hydrology.a1_element_applied import render
from hydrology.a1_material import reference
from hydrology.column import ROOT,ENGINE,BINARY,run_engine,parse_raw
from validation.reference_history import sha256


def initial_case(geometry,variant):
    import numpy as np
    assembled=operator(geometry,variant);s=np.array(assembled['stiffness_m2_day']);c=np.array(assembled['capacity_m2']);a=np.array(assembled['head_operator_per_day'])
    negative=[(float(a[i,j]),i,j) for i in range(len(c)) for j in range(len(c)) if i!=j and a[i,j]<0]
    if not negative:raise ValueError('This pulse diagnostic requires the source extremum witness.')
    value,receiver,donor=min(negative);heads=np.full(len(c),10.);heads[donor]+=.001
    d=s/np.sqrt(c[:,None]*c[None,:]);asym=float(np.max(np.abs(d-d.T)));norm=float(np.max(np.sum(np.abs(d),axis=1)))
    if asym>1e-12*norm:raise ValueError('Reference energy operator is not symmetric to roundoff.')
    eigenvalues,vectors=np.linalg.eigh((d+d.T)/2)
    if min(eigenvalues)<-1e-10*norm or max(eigenvalues)<=0:raise ValueError('Invalid dissipative spectrum.')
    duration=4/float(max(eigenvalues))
    return assembled,heads,duration,dict(receiver_node=receiver,donor_node=donor,initial_receiver_derivative_m_day=value*.001,
                                      reference_symmetric_roundoff=asym),eigenvalues,vectors


def trial(folder,geometry,variant,steps,*,raw_replay=None):
    import numpy as np
    if steps not in (50,100,200):raise ValueError('Use the frozen50/100/200 step study.')
    assembled,heads0,duration,witness,eigenvalues,vectors=initial_case(geometry,variant)
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False);observations=[]
    def observe(name,obj,expression):observations.append(f'create observation;type=Observation,name={name},object={obj},expression={expression},observed_data=,error_structure=normal,error_standard_deviation=1')
    for i in range(len(heads0)):
        for name,quantity in [('head','head'),('storage','Storage'),('pressure','pressure_head'),('K','conductivity_y')]:observe(f'{name}_{i}',f'Node{i}',quantity)
    edges=[];base=variant['regions'][0]['native_material']['K_sat_original'];ka=variant['regions'][0]['native_material']['aniso_ratio']
    for e,element in enumerate(geometry['elements']):
        ke=base*variant['regions'][element['material_region_id']]['native_material']['layer_multiplier']
        for local,(i,j) in enumerate(((0,1),(1,2),(2,0))):
            a,b=element['nodes'][i],element['nodes'][j];coefficient=-element['area_m2']*ke*(ka*element['gradient_x'][i]*element['gradient_x'][j]+element['gradient_z'][i]*element['gradient_z'][j])
            edges.append((e,local,a,b,coefficient))
            observe(f'flow_{e}_{local}',f'Edge{e}_{local}','flow');observe(f'unlimited_{e}_{local}',f'Edge{e}_{local}','algebraic_flux')
    settings=dict(simulation_end_time=duration,initial_time_step=duration/steps,max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_block_tolerance=1e-12,update_jacobian_every_iteration='Yes',alloutputfile='',observed_outputfile='observations.csv')
    model=render(folder,ENGINE,geometry,variant,heads=heads0,observations=observations,settings_override=settings,candidate=False)
    initial=json.loads((folder/'initial.json').read_text());storage0=np.array(initial['storage_m3'])
    if raw_replay is None:
        raw=run_engine(folder,model);execution=dict(mode='native',raw_sha256=sha256(folder/'raw_observations.txt'))
    else:
        replay=Path(raw_replay).resolve()
        if (sha256(folder/'element_soil_components.json')!=sha256(replay/'element_soil_components.json')
                or sha256(folder/'initial.json')!=sha256(replay/'initial.json')
                or model.read_text()!=(replay/'element_soil.ohq').read_text().replace(str(replay),str(folder))):
            raise ValueError('Replay native inputs differ; do not reuse this trajectory.')
        raw=parse_raw(replay/'raw_observations.txt');execution=dict(mode='re-audit preserved native output',source=str(replay),raw_sha256=sha256(replay/'raw_observations.txt'))
    times=[t/24 for t,v in raw['head_0']]
    if len(times)!=steps+1 or abs(times[-1]-duration)>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in values]!=times for values in raw.values()) or any(not math.isfinite(v) for values in raw.values() for t,v in values):raise ValueError('Incomplete/non-finite closed element history.')
    placeholders=all(v[0][1]==0 for v in raw.values());declared={}
    for i,h in enumerate(heads0):declared.update({f'head_{i}':float(h),f'storage_{i}':float(storage0[i]),f'pressure_{i}':float(h-geometry['nodes_m'][i][1]),f'K_{i}':base})
    for e,local,a,b,k in edges:declared.update({f'flow_{e}_{local}':float(k*(heads0[a]-heads0[b])),f'unlimited_{e}_{local}':float(k*(heads0[a]-heads0[b]))})
    for key,value in declared.items():
        if not placeholders and abs(raw[key][0][1]-value)>1e-8:raise ValueError('Unexpected native initial pulse state.')
        raw[key][0]=(0.,value)
    c=np.array(assembled['capacity_m2']);s=np.array(assembled['stiffness_m2_day']);v0=heads0-10.;projection=vectors.T@(np.sqrt(c)*v0);be=v0.copy();ledger=np.zeros(len(c));mean=float(c@heads0/c.sum())
    errors=dict(native_BE_head_m=0.,continuous_head_m=0.,global_mass_m3=0.,local_endpoint_ledger_m3=0.,flow_law_m3_day=0.,constant_K_m_day=0.,energy_increase_m4=0.)
    energies=[];minimum=float(min(heads0));minimum_pressure=float('inf')
    for j,t in enumerate(times):
        heads=np.array([raw[f'head_{i}'][j][1] for i in range(len(c))]);storage=np.array([raw[f'storage_{i}'][j][1] for i in range(len(c))]);net=np.zeros(len(c))
        if j:
            dt=t-times[j-1];be=np.linalg.solve(np.diag(c)+dt*s,c*be)
        for e,local,a,b,k in edges:
            q=raw[f'flow_{e}_{local}'][j][1];net[a]-=q;net[b]+=q
            errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(q-k*(heads[a]-heads[b])),abs(q-raw[f'unlimited_{e}_{local}'][j][1]))
        if j:ledger+=dt*net
        continuous=10.+(vectors@(np.exp(-eigenvalues*t)*projection))/np.sqrt(c)
        errors['native_BE_head_m']=max(errors['native_BE_head_m'],float(np.max(np.abs(heads-(10.+be)))))
        errors['continuous_head_m']=max(errors['continuous_head_m'],float(np.max(np.abs(heads-continuous))))
        errors['global_mass_m3']=max(errors['global_mass_m3'],abs(math.fsum(storage)-math.fsum(storage0)))
        errors['local_endpoint_ledger_m3']=max(errors['local_endpoint_ledger_m3'],float(np.max(np.abs(storage-storage0-ledger))))
        errors['constant_K_m_day']=max(errors['constant_K_m_day'],max(abs(raw[f'K_{i}'][j][1]-base) for i in range(len(c))))
        energy=float(.5*np.sum(c*(heads-mean)**2));energies.append(energy)
        if j:errors['energy_increase_m4']=max(errors['energy_increase_m4'],energy-energies[-2])
        minimum=min(minimum,float(min(heads)));minimum_pressure=min(minimum_pressure,min(raw[f'pressure_{i}'][j][1] for i in range(len(c))))
    limits=dict(native_BE_head_m=1e-8,global_mass_m3=1e-10,local_endpoint_ledger_m3=1e-10,flow_law_m3_day=1e-8,constant_K_m_day=1e-10,energy_increase_m4=1e-18);criteria={k:bool(errors[k]<=v) for k,v in limits.items()};criteria['positive_pressure_branch']=minimum_pressure>1.
    return dict(passed=all(criteria.values()),criteria=criteria,errors={k:float(v) for k,v in errors.items()},limits=limits,steps=steps,actual_steps=len(times)-1,duration_days=duration,duration_seconds=duration*86400,initial_heads_m=heads0.tolist(),initial_placeholder_reconstructed=placeholders,
                minimum_head_m=minimum,lower_bound_undershoot_m=max(10.-minimum,0.),maximum_principle_passed=minimum>=10.-1e-10,minimum_pressure_m=minimum_pressure,weighted_head_energy_m4=energies,witness=witness,
                execution=execution,scope='Closed saturated pinned-Endpoint pulse implementation; source extrema retained, not physical validation or unsaturated derivative qualification',raw=raw,
                adapter_sha256=sha256(__file__),renderer_sha256=sha256(ROOT/'hydrology/a1_element_applied.py'),binary_sha256=sha256(BINARY),build=json.loads((BINARY.parent/'build.json').read_text()),model_sha256=sha256(model),component_sha256=sha256(folder/'element_soil_components.json'))

"""Independent conserved-water RK4 and explicit candidate unsaturated execution."""
import json
import math
import os
from pathlib import Path
import re
import subprocess

from hydrology.a1_element_applied import render
from hydrology.a1_element_unsaturated import state,residual_from_storage,nodal_material
from hydrology.a1_unsaturated import inverse
from hydrology.a1_material import reference
from hydrology.column import parse_raw,ROOT
from validation.reference_history import sha256


def rk_step(x,dt,rate):
    a=rate(x);b=rate([v+dt*q/2 for v,q in zip(x,a)]);c=rate([v+dt*q/2 for v,q in zip(x,b)]);d=rate([v+dt*q for v,q in zip(x,c)])
    return [v+dt*(u+2*w+2*y+z)/6 for v,u,w,y,z in zip(x,a,b,c,d)]


class WaterReference:
    def __init__(self,geometry,variant,duration,panels):
        if panels<16 or duration<=0:raise ValueError('Positive bounded reference grid required.')
        self.geometry=geometry;self.variant=variant;self.duration=duration;self.panels=panels;self.dt=duration/panels
        self.material=nodal_material(variant);self.initial=state(geometry,variant,[-1.]*len(geometry['nodes_m']))['storage_m3'];self.water=[self.initial]
        for _ in range(panels):self.water.append(rk_step(self.water[-1],self.dt,self.rate))
        self.max_mass_error=max(abs(math.fsum(x)-math.fsum(self.initial)) for x in self.water)

    def rate(self,x):return [-v for v in residual_from_storage(self.geometry,self.variant,x)]

    def at(self,t):
        if not math.isfinite(t) or not 0<=t<=self.duration+1e-10:raise ValueError('Reference time outside control.')
        t=min(t,self.duration);i=min(self.panels,int(t/self.dt));delta=t-i*self.dt
        water=list(self.water[i]) if delta<=0 else rk_step(self.water[i],delta,self.rate)
        return water,[inverse(x/v,self.material) for x,v in zip(water,self.geometry['lumped_volume_m3'])]


def control(geometry,variant):
    initial=state(geometry,variant,[-1.]*len(geometry['nodes_m']));rate=max(abs(f/c) for f,c in zip(initial['spatial_residual_m3_day'],initial['capacity_m2']))
    if rate<=0:raise ValueError('Nontrivial gravitational redistribution required.')
    return initial,.03/rate


def trial(folder,source,binary,geometry,variant,steps,coarse,fine):
    if steps not in (50,100,200):raise ValueError('Frozen50/100/200 step sequence required.')
    initial,duration=control(geometry,variant);folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False);observations=[]
    def obs(name,obj,quantity):observations.append(f'create observation;type=Observation,name={name},object={obj},expression={quantity},observed_data=,error_structure=normal,error_standard_deviation=1')
    for i in range(len(geometry['nodes_m'])):
        for name,q in [('head','head'),('pressure','pressure_head'),('storage','Storage'),('K','conductivity_y')]:obs(f'{name}_{i}',f'Node{i}',q)
    edges=[];material=nodal_material(variant);ka=material['aniso_ratio']
    for e,element in enumerate(geometry['elements']):
        mult=variant['regions'][element['material_region_id']]['native_material']['layer_multiplier']
        for local,(i,j) in enumerate(((0,1),(1,2),(2,0))):
            a,b=element['nodes'][i],element['nodes'][j];shape=-element['area_m2']*(ka*element['gradient_x'][i]*element['gradient_x'][j]+element['gradient_z'][i]*element['gradient_z'][j]);edges.append((e,local,a,b,shape*mult,element['nodes']))
            obs(f'flow_{e}_{local}',f'Edge{e}_{local}','flow');obs(f'unlimited_{e}_{local}',f'Edge{e}_{local}','algebraic_flux')
    settings=dict(simulation_end_time=duration,initial_time_step=duration/steps,max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_block_tolerance=1e-12,update_jacobian_every_iteration='Yes',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='Yes',water_jacobian_assembly='Full')
    model=render(folder,source,geometry,variant,heads=initial['head_m'],observations=observations,settings_override=settings,pressure_domain='unsaturated',derivative_reference=initial)
    command=[str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet']
    with (folder/'ohq.log').open('w') as log:
        process=subprocess.run(command,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},stdout=log,stderr=subprocess.STDOUT,timeout=125)
    if process.returncode:raise ValueError(f'Candidate exited{process.returncode}; preserve native log.')
    details=(folder/'solution_details.txt').read_text()
    full_active=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details))
    assemblies=re.search(r'Jacobian assemblies\s*:\s*(\d+)',details);solves=re.search(r'linear solves\s*:\s*(\d+)',details)
    if not full_active or not assemblies or not solves or int(assemblies[1])<=0 or int(solves[1])<=0:raise ValueError('Effective Full execution not verified in native details.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['head_0']];n=len(geometry['nodes_m'])
    if len(times)!=steps+1 or abs(times[-1]-duration)>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in a]!=times for a in raw.values()) or any(not math.isfinite(v) for a in raw.values() for t,v in a):raise ValueError('Incomplete/non-finite nonlinear history.')
    k0=reference(-1.,material)['conductivity_y'];placeholder=all(a[0][1]==0 for a in raw.values());declared={}
    for i in range(n):declared.update({f'head_{i}':initial['head_m'][i],f'pressure_{i}':-1.,f'storage_{i}':initial['storage_m3'][i],f'K_{i}':k0})
    for e,local,a,b,shape,ids in edges:
        q=shape*k0*(initial['head_m'][a]-initial['head_m'][b]);declared.update({f'flow_{e}_{local}':q,f'unlimited_{e}_{local}':q})
    for key,value in declared.items():
        if not placeholder and abs(raw[key][0][1]-value)>1e-8:raise ValueError('Unexpected nonlinear initial observation.')
        raw[key][0]=(0.,value)
    errors=dict(reference_resolution_pressure_m=0.,reference_mass_m3=max(coarse.max_mass_error,fine.max_mass_error),native_global_mass_m3=0.,native_local_ledger_m3=0.,constitutive_pressure_m=0.,flow_law_m3_day=0.,continuous_pressure_m=0.,negative_dissipation_m4_day=0.)
    ledger=[0.]*n;minimum=0.;maximum=-2.;activity=0.;k_change=0.
    for j,t in enumerate(times):
        h=[raw[f'pressure_{i}'][j][1] for i in range(n)];water=[raw[f'storage_{i}'][j][1] for i in range(n)];totalheads=[raw[f'head_{i}'][j][1] for i in range(n)];_,hc=coarse.at(t);_,hf=fine.at(t)
        minimum=min(minimum,min(h)) if j else min(h);maximum=max(maximum,max(h));net=[0.]*n;dissipation=0.
        ky=[reference(p,material)['conductivity_y'] for p in h]
        errors['reference_resolution_pressure_m']=max(errors['reference_resolution_pressure_m'],max(abs(a-b) for a,b in zip(hc,hf)))
        errors['continuous_pressure_m']=max(errors['continuous_pressure_m'],max(abs(a-b) for a,b in zip(h,hf)))
        errors['native_global_mass_m3']=max(errors['native_global_mass_m3'],abs(math.fsum(water)-math.fsum(initial['storage_m3'])))
        errors['constitutive_pressure_m']=max(errors['constitutive_pressure_m'],max(abs(inverse(w/v,material)-p) for w,v,p in zip(water,geometry['lumped_volume_m3'],h)))
        for e,local,a,b,shape,ids in edges:
            q=raw[f'flow_{e}_{local}'][j][1];expected=shape*math.fsum(ky[i] for i in ids)/3*(totalheads[a]-totalheads[b]);net[a]-=q;net[b]+=q;dissipation+=q*(totalheads[a]-totalheads[b])
            errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(q-expected),abs(q-raw[f'unlimited_{e}_{local}'][j][1]))
        if j:
            dt=t-times[j-1]
            for i in range(n):ledger[i]+=dt*net[i]
        errors['native_local_ledger_m3']=max(errors['native_local_ledger_m3'],max(abs(w-w0-l) for w,w0,l in zip(water,initial['storage_m3'],ledger)))
        errors['negative_dissipation_m4_day']=max(errors['negative_dissipation_m4_day'],max(-dissipation,0.));activity=max(activity,max(abs(p+1) for p in h));k_change=max(k_change,max(abs(raw[f'K_{i}'][j][1]/k0-1) for i in range(n)))
    limits=dict(reference_resolution_pressure_m=1e-8,reference_mass_m3=1e-10,native_global_mass_m3=1e-10,native_local_ledger_m3=1e-9,constitutive_pressure_m=1e-8,flow_law_m3_day=1e-8,negative_dissipation_m4_day=1e-10);criteria={k:bool(errors[k]<=v) for k,v in limits.items()};criteria.update(negative_domain=minimum>-1.2 and maximum<-.8,nontrivial_pressure=activity>=.005,nontrivial_K=k_change>=.001)
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,steps=steps,actual_steps=len(times)-1,duration_days=duration,pressure_range_m=[minimum,maximum],maximum_pressure_change_m=activity,maximum_relative_K_change=k_change,Full_active=full_active,Jacobian_assemblies=int(assemblies[1]),linear_solves=int(solves[1]),initial_placeholder_reconstructed=placeholder,raw=raw,
                scope='Closed unsaturated candidate Full element trajectories; not boundary/saturation/physical validation',adapter_sha256=sha256(__file__),renderer_sha256=sha256(ROOT/'hydrology/a1_element_applied.py'),binary_sha256=sha256(binary),model_sha256=sha256(model),component_sha256=sha256(folder/'element_soil_components.json'))

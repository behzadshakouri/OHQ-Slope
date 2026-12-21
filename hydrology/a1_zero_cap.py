"""Zero-pressure cap conditioning with raw native pressure and exact water reference."""
import math
import os
from pathlib import Path
import re
import subprocess

from hydrology.a1_material import reference,validate_material
from hydrology.a1_unsaturated import inverse
from hydrology.a1_node_cap import render,TEMPLATE,SCALE
from hydrology.column import parse_raw,ROOT
from validation.reference_history import sha256

W_TOL=1e-11


def head_from_water(w,p):
    saturated=p['porosity']*p['maximum_saturation']
    return (w-saturated)/p['specific_storage'] if w>=saturated else inverse(w,p)


def specification(material,volume,mode):
    material=validate_material(dict(material,layer_multiplier=1.))
    if not math.isfinite(volume) or volume<=0 or mode not in ('activation','release'):raise ValueError('Positive volume and explicit zero-cap mode required.')
    cap=volume*reference(0.,material)['water_content'];initial_dry=volume*reference(-.1,material)['water_content'];event=(cap-initial_dry)/.01
    return dict(material=material,volume=volume,cap=cap,initial=initial_dry if mode=='activation' else cap,h0=-.1 if mode=='activation' else 0.,rain=.01 if mode=='activation' else -.01,duration=2*event if mode=='activation' else .5*event,initial_coordinate=1.)


def run(folder,source,binary,material,volume,mode,steps):
    s=specification(material,volume,mode);p=s['material'];folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    model,_=render(folder,source,mode,steps,custom_spec=s,write_jacobian_reference=False)
    with (folder/'ohq.log').open('w') as log:process=subprocess.run([str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},timeout=125)
    if process.returncode:raise ValueError('Zero-cap native solve failed; preserve logs.')
    full=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',(folder/'solution_details.txt').read_text()))
    if not full:raise ValueError('Effective Full not verified.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['water']]
    if len(times)!=steps+1 or abs(times[-1]-s['duration'])>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in values]!=times for values in raw.values()) or any(not math.isfinite(v) for values in raw.values() for t,v in values):raise ValueError('Incomplete/nonfinite zero-cap history.')
    declared=dict(water=s['initial'],pressure=s['h0'],coordinate=1.,reaction=0.,constraint=0.,gap=s['cap']-s['initial'],rain_water=10.,collector_water=10.,inflow=s['rain'],soil_outflow=0.,collected=0.)
    placeholder=all(a[0][1]==0 for a in raw.values())
    for name,value in declared.items():
        if not placeholder and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected initial zero-cap state.')
        raw[name][0]=(0.,value)
    errors=dict(volumetric_water=0.,point_pressure_m=0.,native_saved_point_pressure_m=0.,reaction_m3_day=0.,constraint_m3_day=0.,global_mass_m3=0.,local_ledger_m3=0.,cap_violation_m3=0.,negative_reaction_m3_day=0.,transfer_law_m3_day=0.)
    previous=s['initial'];ledger=collector=0.;minimum_coordinate=2.;band_pass=True;band_width=0.;minimum_pressure=1.;maximum_pressure=-1.;bands=[]
    for i,t in enumerate(times):
        if i:
            dt=t-times[i-1];expected=min(previous+dt*s['rain'],s['cap']);expected_e=(previous+dt*s['rain']-expected)/dt;previous=expected;ledger+=dt*(raw['inflow'][i][1]-raw['soil_outflow'][i][1]);collector+=dt*raw['collected'][i][1]
        else:expected=s['initial'];expected_e=0.
        continuous=min(s['initial']+s['rain']*t,s['cap']);wref=continuous/volume;lo=head_from_water(wref-W_TOL,p);hi=head_from_water(wref+W_TOL,p);point=head_from_water(wref,p);h=raw['pressure'][i][1];water=raw['water'][i][1];e=raw['reaction'][i][1];coordinate=raw['coordinate'][i][1]
        band_pass=band_pass and lo<=h<=hi;band_width=max(band_width,hi-lo);minimum_coordinate=min(minimum_coordinate,coordinate);minimum_pressure=min(minimum_pressure,h);maximum_pressure=max(maximum_pressure,h);bands.append(dict(time_day=t,lower_head_m=lo,upper_head_m=hi,reference_head_m=point))
        errors['volumetric_water']=max(errors['volumetric_water'],abs(water-expected)/volume,abs(water-continuous)/volume);errors['point_pressure_m']=max(errors['point_pressure_m'],abs(h-point));errors['reaction_m3_day']=max(errors['reaction_m3_day'],abs(e-expected_e));errors['constraint_m3_day']=max(errors['constraint_m3_day'],abs(raw['constraint'][i][1]));errors['global_mass_m3']=max(errors['global_mass_m3'],abs(water+raw['rain_water'][i][1]+raw['collector_water'][i][1]-s['initial']-20))
        if i:errors['native_saved_point_pressure_m']=max(errors['native_saved_point_pressure_m'],abs(h-point))
        errors['local_ledger_m3']=max(errors['local_ledger_m3'],abs(water-s['initial']-ledger),abs(raw['collector_water'][i][1]-10-collector),abs(raw['rain_water'][i][1]-(10-s['rain']*t)));errors['cap_violation_m3']=max(errors['cap_violation_m3'],max(water-s['cap'],0.));errors['negative_reaction_m3_day']=max(errors['negative_reaction_m3_day'],max(-e,0.));errors['transfer_law_m3_day']=max(errors['transfer_law_m3_day'],abs(raw['soil_outflow'][i][1]-e),abs(raw['collected'][i][1]-e-raw['constraint'][i][1]),abs(e-SCALE*(coordinate-1)))
    limits=dict(volumetric_water=W_TOL,reaction_m3_day=1e-8,constraint_m3_day=1e-10,global_mass_m3=1e-10,local_ledger_m3=1e-10,cap_violation_m3=1e-10,negative_reaction_m3_day=1e-10,transfer_law_m3_day=1e-10);criteria={k:errors[k]<=v for k,v in limits.items()};criteria.update(pressure_conditioning_band=band_pass,positive_coordinate=minimum_coordinate>=.9)
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,mode=mode,steps=steps,actual_steps=len(times)-1,volume_m3=volume,minimum_coordinate=minimum_coordinate,maximum_conditioning_width_m=band_width,native_pressure_range_m=[minimum_pressure,maximum_pressure],conditioning_bands=bands,Full_active=full,initial_placeholder_reconstructed=placeholder,raw=raw,
                scope='Isolated zero-pressure cap conditioning; raw heads retained, no spatial saturation/boundary coupling or physical validation',adapter_sha256=sha256(__file__),renderer_sha256=sha256(ROOT/'hydrology/a1_node_cap.py'),template_sha256=sha256(TEMPLATE),binary_sha256=sha256(binary),model_sha256=sha256(model))

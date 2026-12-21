"""Generic scaled-water material, emptying and zero-cap component gates."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_scaled_water import MU,REACTION_SCALE,execute,observation,components
from hydrology.a1_material import reference
from hydrology.a1_zero_cap import specification,head_from_water,W_TOL
from hydrology.a1_elements import mesh
from hydrology.column import ROOT
from scripts.a1_element_nonlinear import candidate
from validation.reference_history import sha256,write_json


def soil(name,p,volume,h):
    values=dict(p,area=volume,depth=1,centroid_elevation=0,initial_water_content=reference(h,p)['water_content'],water_scale=MU)
    return f'create block;type=A1 Scaled Reference Soil,name={name},'+','.join(f'{k}={v:.17g}' for k,v in values.items())

def ledger(name,stock):return f'create block;type=A1 Scaled Ledger,name={name},initial_physical_water={stock:.17g},water_scale={MU:.17g},head=0'


def sealed(folder,source,binary,materials,volumes):
    states=[];body=[];quantities=('pressure_head','water_content','Se','theta','conductivity_y','conductivity_x','physical_water','Storage')
    for fit,p in materials.items():
        for label,volume in volumes:
            for h in (-1.8,-.1,.1):
                i=len(states);r=reference(h,p);states.append(dict(fit=fit,volume_m3=volume,head_m=h,reference=r));body.append(soil(f'Point{i}',p,volume,h));body.extend(observation(f'{q}_{i}',f'Point{i}',q) for q in quantities)
    raw,times=execute(folder,source,binary,body,1e-6,1);errors={q:0. for q in quantities}
    for i,state in enumerate(states):
        r=state['reference'];targets=dict(r,physical_water=state['volume_m3']*r['water_content'],Storage=state['volume_m3']*r['water_content']/MU)
        for q in quantities:errors[q]=max(errors[q],abs(raw[f'{q}_{i}'][-1][1]-targets[q]))
    limits={q:(1e-8 if q=='pressure_head' else 1e-9 if q=='Storage' else 1e-10) for q in quantities};criteria={q:errors[q]<=v for q,v in limits.items()};r=dict(passed=all(criteria.values()),states=states,errors=errors,limits=limits,criteria=criteria,scope='Sealed generic nonlinear law/units only, no spatial or time accuracy claim');write_json(folder/'summary.json',r);return r


def depletion(folder,source,binary):
    x0=2.1e-4;y0=2e-4;rate=.01;duration=.04;body=[ledger('Source',x0),ledger('Sink',y0),f'create link;type=A1 Scaled Prescribed Exchange,name=Drain,from=Source,to=Sink,rate_m3_day={rate:.17g}',observation('source','Source','physical_water'),observation('sink','Sink','physical_water'),observation('flow','Drain','physical_flow'),observation('source_coordinate','Source','Storage')];raw,times=execute(folder,source,binary,body,duration,100)
    for k,v in dict(source=x0,sink=y0,flow=rate,source_coordinate=x0/MU).items():raw[k][0]=(0.,v)
    errors=dict(reference_water_m3=0.,global_water_m3=0.,local_ledger_m3=0.,accepted_flow_m3_day=0.,negative_water_m3=0.);old=x0;integral=0.;limited=False
    for j,t in enumerate(times):
        expected=max(x0-rate*t,0.);flow=rate
        if j:dt=t-times[j-1];flow=(old-expected)/dt;integral+=dt*raw['flow'][j][1]
        old=expected;s=raw['source'][j][1];d=raw['sink'][j][1];errors['reference_water_m3']=max(errors['reference_water_m3'],abs(s-expected),abs(d-(x0+y0-expected)));errors['global_water_m3']=max(errors['global_water_m3'],abs(s+d-x0-y0));errors['local_ledger_m3']=max(errors['local_ledger_m3'],abs(s-x0+integral),abs(d-y0-integral));errors['accepted_flow_m3_day']=max(errors['accepted_flow_m3_day'],abs(raw['flow'][j][1]-flow));errors['negative_water_m3']=max(errors['negative_water_m3'],max(-s,-d,0.));limited=limited or (t>x0/rate and raw['flow'][j][1]<rate*.9)
    limits=dict(reference_water_m3=1e-10,global_water_m3=1e-10,local_ledger_m3=1e-10,accepted_flow_m3_day=1e-8,negative_water_m3=1e-13);criteria={k:errors[k]<=v for k,v in limits.items()};criteria.update(limiter_activated=limited,source_empty=abs(raw['source'][-1][1])<=1e-13,late_flow_stopped=abs(raw['flow'][-1][1])<=1e-10);r=dict(passed=all(criteria.values()),errors=errors,limits=limits,criteria=criteria,actual_steps=len(times)-1,empty_time_day=x0/rate,scope='Finite ledger exact physical empty/limiter scaling; no Soil evaluated below retention domain');write_json(folder/'summary.json',r);return r


def zero(folder,source,binary,p,volume,mode):
    s=specification(p,volume,mode);stock=max(2*abs(s['rain'])*s['duration'],MU);tau=s['duration'];body=[soil('Soil',s['material'],volume,s['h0']),ledger('Rain',stock),ledger('Collector',stock),f'create block;type=A1 Scaled Reaction Controller,name=Cap,water_scale={MU:.17g},cap_coordinate={s["cap"]/MU:.17g},flux_scale={REACTION_SCALE:.17g},constraint_time={tau:.17g},initial_coordinate=1',f'create link;type=A1 Scaled Prescribed Exchange,name=RainFace,from=Rain,to=Soil,rate_m3_day={s["rain"]:.17g}','create link;type=A1 Scaled Reaction Transfer,name=Reaction,from=Soil,to=Cap','create link;type=A1 Scaled Reaction Closure,name=Closure,from=Cap,to=Collector']
    mapping=dict(water=('Soil','physical_water'),pressure=('Soil','pressure_head'),K=('Soil','conductivity_y'),eta=('Soil','Storage'),coordinate=('Cap','Storage'),reaction=('Cap','reaction'),constraint=('Cap','constraint'),rain_water=('Rain','physical_water'),collector_water=('Collector','physical_water'),inflow=('RainFace','physical_flow'),soil_outflow=('Reaction','physical_flow'),collected=('Closure','physical_flow'));body.extend(observation(name,*loc) for name,loc in mapping.items());raw,times=execute(folder,source,binary,body,s['duration'],100)
    if len(times)!=101:raise ValueError('Exact100-step zero-cap control required.')
    initial=dict(water=s['initial'],pressure=s['h0'],K=reference(s['h0'],s['material'])['conductivity_y'],eta=s['initial']/MU,coordinate=1.,reaction=0.,constraint=0.,rain_water=stock,collector_water=stock,inflow=s['rain'],soil_outflow=0.,collected=0.)
    if not all(a[0][1]==0 for a in raw.values()):raise ValueError('Declared initial placeholder convention changed.')
    for k,v in initial.items():raw[k][0]=(0.,v)
    errors=dict(volumetric_water=0.,point_head_m=0.,point_K_m_day=0.,reaction_m3_day=0.,constraint_m3_day=0.,global_water_m3=0.,local_ledger_m3=0.,flow_law_m3_day=0.,cap_violation_m3=0.,negative_reaction_m3_day=0.);previous=s['initial'];integral=collector=0.;head_band=K_band=True;max_width=0.;minimum=math.inf
    for j,t in enumerate(times):
        if j:dt=t-times[j-1];expected=min(previous+dt*s['rain'],s['cap']);expected_e=(previous+dt*s['rain']-expected)/dt;previous=expected;integral+=dt*(raw['inflow'][j][1]-raw['soil_outflow'][j][1]);collector+=dt*raw['collected'][j][1]
        else:expected=s['initial'];expected_e=0.
        continuous=min(s['initial']+s['rain']*t,s['cap']);wref=continuous/volume;lo=head_from_water(wref-W_TOL,s['material']);hi=head_from_water(wref+W_TOL,s['material']);h=raw['pressure'][j][1];point=head_from_water(wref,s['material']);ky=raw['K'][j][1];klo=reference(lo,s['material'])['conductivity_y'];khi=reference(hi,s['material'])['conductivity_y'];head_band=head_band and lo<=h<=hi;K_band=K_band and klo-1e-10<=ky<=khi+1e-10;max_width=max(max_width,hi-lo);water=raw['water'][j][1];e=raw['reaction'][j][1];minimum=min(minimum,water,raw['rain_water'][j][1],raw['collector_water'][j][1]);errors['volumetric_water']=max(errors['volumetric_water'],abs(water-expected)/volume,abs(water-continuous)/volume);errors['point_head_m']=max(errors['point_head_m'],abs(h-point));errors['point_K_m_day']=max(errors['point_K_m_day'],abs(ky-reference(point,s['material'])['conductivity_y']));errors['reaction_m3_day']=max(errors['reaction_m3_day'],abs(e-expected_e));errors['constraint_m3_day']=max(errors['constraint_m3_day'],abs(raw['constraint'][j][1]));errors['global_water_m3']=max(errors['global_water_m3'],abs(water+raw['rain_water'][j][1]+raw['collector_water'][j][1]-s['initial']-2*stock));errors['local_ledger_m3']=max(errors['local_ledger_m3'],abs(water-s['initial']-integral),abs(raw['collector_water'][j][1]-stock-collector),abs(raw['rain_water'][j][1]-stock+s['rain']*t));errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(raw['inflow'][j][1]-s['rain']),abs(raw['soil_outflow'][j][1]-e),abs(raw['collected'][j][1]-e-raw['constraint'][j][1]),abs(e-REACTION_SCALE*(raw['coordinate'][j][1]-1)));errors['cap_violation_m3']=max(errors['cap_violation_m3'],max(water-s['cap'],0.));errors['negative_reaction_m3_day']=max(errors['negative_reaction_m3_day'],max(-e,0.))
    limits=dict(volumetric_water=W_TOL,reaction_m3_day=1e-8,constraint_m3_day=1e-10,global_water_m3=1e-10,local_ledger_m3=1e-10,flow_law_m3_day=1e-10,cap_violation_m3=1e-10,negative_reaction_m3_day=1e-10);criteria={k:errors[k]<=v for k,v in limits.items()};criteria.update(pressure_conditioning_band=bool(head_band),K_conditioning_band=bool(K_band),positive_physical_water=minimum>0,reaction_coordinate_positive=min(v for t,v in raw['coordinate'])>=.9);r=dict(passed=all(criteria.values()),errors=errors,limits=limits,criteria=criteria,mode=mode,volume_m3=volume,actual_steps=100,maximum_head_band_width_m=max_width,scope='Generic nonlinear scaled-water zero cap only; raw pressure/K point errors retained, no spatial qualification');write_json(folder/'summary.json',r);return r


def study(source,build,registration,output):
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());output.mkdir(exist_ok=False);binary,provenance=candidate(source,build,output);files=[ROOT/f for f in ('hydrology/a1_scaled_water.py','hydrology/a1_zero_cap.py','hydrology/a1_material.py','hydrology/a1_elements.py','components/a1_reference_soil.json','components/a1_node_cap.json','components/a1_exchange_diagnostic.json')]+[Path(__file__)];provenance.update(profile_sha256={str(f):sha256(f) for f in files},registration_sha256=sha256(registration));write_json(output/'provenance.json',provenance);g=mesh(8,4,case['source_metadata']);volumes=[('unit',1.),('coarse_min',min(g['lumped_volume_m3']))];materials={fit:dict(v['regions'][3]['native_material'],layer_multiplier=1.) for fit,v in case['variants'].items()};records=[];current='sealed'
    try:
        r=sealed(output/'sealed',source,binary,materials,volumes);records.append(dict(case='sealed',**r))
        if not r['passed']:raise ValueError('Generic material gate failed.')
        current='depletion';r=depletion(output/current,source,binary);records.append(dict(case=current,**r))
        if not r['passed']:raise ValueError('Physical-empty/limiter gate failed; stop zero caps.')
        for fit,p in materials.items():
            for label,volume in volumes:
                for mode in ('activation','release'):
                    current=f'{fit}_{label}_{mode}';r=zero(output/current,source,binary,p,volume,mode);records.append(dict(case=current,fit=fit,**r));write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
                    if not r['passed']:raise ValueError('Generic zero-cap gate failed; stop.')
        unchanged=sha256(registration)==provenance['registration_sha256'] and sha256(binary)==provenance['binary_sha256'] and all(sha256(f)==h for f,h in provenance['profile_sha256'].items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and all(sha256(Path(case['source'])/f)==h for f,h in case['source_sha256'].items());result=dict(passed=unchanged and len(records)==10 and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,generic_component_controls_qualified=True,spatial_derivatives_qualified=False,ready_for_native_forward=False,scope='Generic scaled-water law/empty/zero-cap component gates only');result['generic_component_controls_qualified']=result['passed'];write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.output);print('Generic scaled-water components passed:',r['passed'])
    if not r['passed']:raise SystemExit('Generic scaled-water gate failed; artifacts retained.')


if __name__=='__main__':main()

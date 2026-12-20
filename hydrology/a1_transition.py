"""Controlled A1 wet/dry storage crossings and separable fixed-head reference."""
from bisect import bisect_right
import math
from pathlib import Path

from hydrology.a1_material import DEFAULT,reference
from hydrology.a1_pair import MATERIAL,CONNECTOR,series_conductance
from hydrology.a1_unsaturated import capacity,inverse
from hydrology.column import ROOT,ENGINE,BINARY,run_engine
from validation.reference_history import sha256

EXCHANGE=ROOT/'components/a1_exchange_diagnostic.json'
W_TOL=1e-11
P=dict(DEFAULT,aniso_ratio=3.)


def inverse_total(w):
    saturated=P['porosity']*P['maximum_saturation']
    return (w-saturated)/P['specific_storage'] if w>=saturated else inverse(w,P)


def flux(h,boundary,axis):
    a=reference(boundary,P)['conductivity_'+axis];b=reference(h,P)['conductivity_'+axis]
    return series_conductance(a,b,axis)*(boundary-h)


class TravelReference:
    """Negative-head squared-coordinate Simpson quadrature + exact positive branch."""
    def __init__(self,direction,axis,panels):
        if direction not in ('wet','dry') or axis not in ('x','y') or not isinstance(panels,int) or panels<64:
            raise ValueError('Invalid travel-reference direction/axis/resolution.')
        self.direction=direction;self.axis=axis
        self.boundary=.2 if direction=='wet' else -.2
        self.initial=-.1 if direction=='wet' else .1
        self.target=.1 if direction=='wet' else -.1
        self.sat=P['porosity']*P['maximum_saturation']
        self.gsat=series_conductance(reference(self.boundary,P)['conductivity_'+axis],reference(0,P)['conductivity_'+axis],axis)
        pos_start,pos_end=(0.,.1) if direction=='wet' else (.1,0.)
        self.tpos=P['specific_storage']/self.gsat*math.log((self.boundary-pos_start)/(self.boundary-pos_end))
        def coordinates(u):
            return (-.1*(1-u)**2,.2*(1-u)) if direction=='wet' else (-.1*u*u,-.2*u)
        def integrand(u):
            h,derivative=coordinates(u)
            return 0. if h==0 else capacity(h,P)/flux(h,self.boundary,axis)*derivative
        self.times=[0.];self.water=[reference(coordinates(0)[0],P)['water_content']]
        total=0.;compensation=0.
        for i in range(panels):
            a=i/panels;b=(i+1)/panels
            delta=(integrand(a)+4*integrand((a+b)/2)+integrand(b))*(b-a)/6
            adjusted=delta-compensation;new=total+adjusted;compensation=(new-total)-adjusted;total=new
            w=reference(coordinates(b)[0],P)['water_content']
            if total>self.times[-1]:self.times.append(total);self.water.append(w)
            else:self.water[-1]=w
        self.tnegative=total;self.duration=total+self.tpos
        self.event_time=total if direction=='wet' else self.tpos

    def water_at(self,t):
        if not math.isfinite(t) or t<0 or t>self.duration+1e-8:
            raise ValueError('Travel reference outside registered time domain.')
        t=min(t,self.duration)
        if self.direction=='wet' and t>self.tnegative:
            h=self.boundary*(1-math.exp(-self.gsat*(t-self.tnegative)/P['specific_storage']))
            return self.sat+P['specific_storage']*h
        if self.direction=='dry' and t<=self.tpos:
            h=self.boundary+(self.initial-self.boundary)*math.exp(-self.gsat*t/P['specific_storage'])
            return self.sat+P['specific_storage']*h
        local=t if self.direction=='wet' else t-self.tpos
        index=bisect_right(self.times,local)
        if index==len(self.times):return self.water[-1]
        if index==0:return self.water[0]
        a,b=self.times[index-1:index+1];x,y=self.water[index-1:index+1]
        return x+(y-x)*(local-a)/(b-a)


def event_time(times,water,saturated):
    for i,(a,b) in enumerate(zip(water,water[1:])):
        if a==saturated:return times[i]
        if (a-saturated)*(b-saturated)<=0 and a!=b:
            return times[i]+(times[i+1]-times[i])*(saturated-a)/(b-a)
    raise ValueError('No saturation crossing occurred.')


def run(folder,direction='wet',axis='y',steps=100,coupled=True):
    if (direction not in ('wet','dry') or axis not in ('x','y') or isinstance(steps,bool)
            or not isinstance(steps,int) or not 10<=steps<=400):
        raise ValueError('Invalid transition direction, axis or steps.')
    sat=P['porosity']*P['maximum_saturation']
    if coupled:
        coarse=TravelReference(direction,axis,4096);fine=TravelReference(direction,axis,8192)
        h0=fine.initial;duration=fine.duration;boundary=fine.boundary;expected_event=fine.event_time
        initial=reference(h0,P)['water_content'];q0=flux(h0,boundary,axis)
    else:
        deficit=sat-reference(-.1,P)['water_content']
        initial=sat-deficit if direction=='wet' else sat+deficit
        target=sat+deficit if direction=='wet' else sat-deficit
        h0=inverse_total(initial);duration=1.;boundary=0.;q0=target-initial;expected_event=.5
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',
           f'addtemplate;filename={MATERIAL}',f'addtemplate;filename={CONNECTOR}',f'addtemplate;filename={EXCHANGE}']
    values=dict(P,area=1,depth=1,centroid_elevation=0,initial_water_content=initial)
    lines.append('create block;type=A1 Reference Soil,name=Cell,'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
    kb=reference(boundary,P)
    lines.append(f'create block;type=A1 Exchange Bath Diagnostic,name=Bath,head={boundary:.17g},conductivity_x={kb["conductivity_x"]:.17g},conductivity_y={kb["conductivity_y"]:.17g}')
    if coupled:
        lines.append(f'create link;type=A1 Axis Series Diagnostic,from=Bath,to=Cell,name=Face,direction_x={int(axis=="x")},face_area=1,distance_s=0.5,distance_e=0.5')
    else:
        lines.append(f'create link;type=A1 Prescribed Exchange Diagnostic,from=Bath,to=Cell,name=Face,rate_m3_day={q0:.17g}')
    obs=[('water','Cell','Storage'),('pressure','Cell','pressure_head'),('retention','Cell','theta'),
         ('bath_storage','Bath','Storage'),('bath_head','Bath','head'),('flow','Face','flow')]
    for name,obj,q in obs:
        lines.append(f'create observation;type=Observation,name={name},object={obj},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=duration,initial_time_step=duration/steps,
                  max_timestep_increase_factor=1,minimum_timestep=1e-10,nr_tolerance=1e-12,nr_block_tolerance=1e-12,
                  update_jacobian_every_iteration='Yes',maximum_time_allowed=120,make_timeseries_uniform='No',
                  record_results='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'transition.ohq';model.write_text('\n'.join(lines)+'\n');raw=run_engine(folder,model)
    times=[t/24 for t,v in raw['water']]
    if abs(times[0])>1e-12 or abs(times[-1]-duration)>1e-10 or any([t/24 for t,v in a]!=times for a in raw.values()):
        raise ValueError('Incomplete transition output.')
    initial_values=dict(water=initial,pressure=h0,retention=reference(h0,P)['theta'],bath_storage=10.,bath_head=boundary,flow=q0)
    placeholder=all(a[0][1]==0 for a in raw.values())
    for name,value in initial_values.items():
        if not placeholder and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected initial transition observation.')
        raw[name][0]=(0.,value)
    water=[v for t,v in raw['water']];pressure=[v for t,v in raw['pressure']]
    maxima=dict(water_error=0.,global_mass_residual_m3=0.,cell_endpoint_ledger_residual_m3=0.,
                reference_resolution_water_difference=0.,pressure_error_m=0.,conditioning_band_width_m=0.,flow_law_error_m3_day=0.)
    ledger=0.;band_pass=True
    for j,t in enumerate(times):
        expected=fine.water_at(t) if coupled else initial+q0*t
        if coupled:
            maxima['reference_resolution_water_difference']=max(maxima['reference_resolution_water_difference'],abs(expected-coarse.water_at(t)))
        else:
            lo,hi=inverse_total(expected-W_TOL),inverse_total(expected+W_TOL)
            band_pass=band_pass and lo<=pressure[j]<=hi
            maxima['conditioning_band_width_m']=max(maxima['conditioning_band_width_m'],hi-lo)
        if j:ledger+=(t-times[j-1])*raw['flow'][j][1]
        maxima['water_error']=max(maxima['water_error'],abs(water[j]-expected))
        maxima['global_mass_residual_m3']=max(maxima['global_mass_residual_m3'],abs(water[j]+raw['bath_storage'][j][1]-initial-10))
        maxima['cell_endpoint_ledger_residual_m3']=max(maxima['cell_endpoint_ledger_residual_m3'],abs(water[j]-initial-ledger))
        maxima['pressure_error_m']=max(maxima['pressure_error_m'],abs(pressure[j]-inverse_total(expected)))
        declared=flux(pressure[j],boundary,axis) if coupled else q0
        maxima['flow_law_error_m3_day']=max(maxima['flow_law_error_m3_day'],abs(raw['flow'][j][1]-declared))
    native_event=event_time(times,water,sat)
    event_error=abs(native_event-expected_event)/duration
    criteria=dict(global_mass=maxima['global_mass_residual_m3']<=1e-10,
                  local_ledger=maxima['cell_endpoint_ledger_residual_m3']<=1e-9,
                  crosses_zero=min(pressure)<-.01 and max(pressure)>.01)
    if coupled:criteria.update(reference_resolution=maxima['reference_resolution_water_difference']<=1e-9)
    else:criteria.update(forced_water=maxima['water_error']<=W_TOL,conditioning_band=band_pass)
    return dict(passed=all(criteria.values()),criteria=criteria,maxima=maxima,axis=axis,direction=direction,
                coupled=coupled,steps=steps,duration_days=duration,native_event_days=native_event,
                reference_event_days=expected_event,event_error_fraction=event_error,raw=raw,
                reference_metadata=(dict(panels=[4096,8192],coarse_duration=coarse.duration,fine_duration=fine.duration) if coupled else dict(forced_water_tolerance=W_TOL)),
                scope='One-cell saturation crossing diagnostic; no spatial/skew/full-slope validation',
                material_sha256=sha256(MATERIAL),connector_sha256=sha256(CONNECTOR),exchange_sha256=sha256(EXCHANGE),
                adapter_sha256=sha256(__file__),binary_sha256=sha256(BINARY),model_sha256=sha256(model))

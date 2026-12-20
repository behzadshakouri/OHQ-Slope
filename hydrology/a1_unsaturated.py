"""Strictly unsaturated two-cell verification with an independent RK4 reference."""
import math
from pathlib import Path

from hydrology.a1_material import DEFAULT, reference,validate_material
from hydrology.a1_pair import run_pair,series_conductance,CONNECTOR,MATERIAL
from hydrology.column import BINARY
from validation.reference_history import sha256

LIMITS=dict(reference_step_halving_max_head_difference_m=1e-8,
            max_global_storage_residual_m3=1e-10,max_endpoint_cell_ledger_residual_m3=1e-10,
            max_constitutive_head_error_m=1e-8,max_darcy_flow_error_m3_day=1e-9)


def inverse(w,p):
    """Independent analytical inverse for unsaturated retention; no clipping."""
    lo=p['porosity']*p['residual_saturation'];hi=p['porosity']*p['maximum_saturation']
    if not math.isfinite(w) or not lo<w<hi:
        raise ValueError('Reference left the strictly unsaturated water-content domain.')
    se=(w-lo)/(hi-lo)
    return -((se**(-1/p['m'])-1)**(1/p['n']))/p['alpha']


def capacity(h,p):
    if not math.isfinite(h) or h>=0:
        raise ValueError('Capacity control requires negative head.')
    dtheta=p['porosity']*(p['maximum_saturation']-p['residual_saturation'])
    return dtheta*p['m']*p['n']*p['alpha']**p['n']*(-h)**(p['n']-1)*(1+(p['alpha']*(-h))**p['n'])**(-p['m']-1)


def initial_case(axis,layer_b):
    if axis not in ('x','y'):
        raise ValueError('Use orthogonal axis x/y.')
    materials=[dict(DEFAULT,aniso_ratio=3.),dict(DEFAULT,aniso_ratio=3.,layer_multiplier=layer_b)]
    for p in materials:validate_material(p)
    elevation=[0.,0.] if axis=='x' else [.5,-.5]
    pressure=[-.5,-.2] if axis=='x' else [-2.,-.5]
    initial=[reference(h,p)['water_content'] for h,p in zip(pressure,materials)]
    k=[reference(h,p)['conductivity_'+axis] for h,p in zip(pressure,materials)]
    g=series_conductance(*k,axis)
    rate=g*sum(1/capacity(h,p) for h,p in zip(pressure,materials))
    return materials,elevation,pressure,initial,1/rate


def rk4_reference(times_days,materials,elevation,initial,axis,max_step):
    """Integrate one independent water-content variable; exact two-cell mass invariant.

    Reference nodes are actual observation times, never interpolated. RK4 uses no
    native pressure evaluations, flows or Newton/Jacobian implementation.
    """
    if (not times_days or times_days[0]!=0 or any(not math.isfinite(t) for t in times_days)
            or any(b<=a for a,b in zip(times_days,times_days[1:]))
            or not math.isfinite(max_step) or max_step<=0):
        raise ValueError('Reference times must increase from zero and step must be positive.')
    total=sum(initial)
    def rate(w):
        pressure=[inverse(w,materials[0]),inverse(total-w,materials[1])]
        k=[reference(h,p)['conductivity_'+axis] for h,p in zip(pressure,materials)]
        g=series_conductance(*k,axis)
        return -g*(pressure[0]+elevation[0]-pressure[1]-elevation[1])
    now=0.;w=initial[0];result=[[inverse(initial[i],materials[i])+elevation[i] for i in range(2)]]
    for target in times_days[1:]:
        # An integer partition lands exactly at each observation time.
        count=max(1,math.ceil((target-now)/max_step));dt=(target-now)/count
        for _ in range(count):
            k1=rate(w);k2=rate(w+dt*k1/2);k3=rate(w+dt*k2/2);k4=rate(w+dt*k3)
            w+=dt*(k1+2*k2+2*k3+k4)/6
        now=target
        result.append([inverse(w,materials[0])+elevation[0],inverse(total-w,materials[1])+elevation[1]])
    return result


def trial(folder,axis='x',layer_b=1.,steps=100):
    materials,elevation,pressure,initial,duration=initial_case(axis,layer_b)
    heads0=[h+z for h,z in zip(pressure,elevation)]
    raw,_,model=run_pair(folder,materials,elevation,heads0,axis,steps,duration)
    times=[t/24 for t,v in raw['flow']]
    coarse=rk4_reference(times,materials,elevation,initial,axis,duration/2048)
    fine=rk4_reference(times,materials,elevation,initial,axis,duration/4096)
    maxima={name:0. for name in LIMITS};ledger=[0.,0.];error=0.;domain=True;bounds=True;activity=0.
    reference_difference=max(abs(a-b) for ca,fi in zip(coarse,fine) for a,b in zip(ca,fi))
    maxima['reference_step_halving_max_head_difference_m']=reference_difference
    for j,t in enumerate(times):
        heads=[raw[f'head_{i}'][j][1] for i in range(2)]
        storage=[raw[f'Storage_{i}'][j][1] for i in range(2)]
        pressures=[raw[f'pressure_head_{i}'][j][1] for i in range(2)]
        if j:
            delta=(t-times[j-1])*raw['flow'][j][1]
            ledger[0]-=delta;ledger[1]+=delta
        maxima['max_global_storage_residual_m3']=max(maxima['max_global_storage_residual_m3'],abs(sum(storage)-sum(initial)))
        maxima['max_endpoint_cell_ledger_residual_m3']=max(maxima['max_endpoint_cell_ledger_residual_m3'],max(abs(storage[i]-initial[i]-ledger[i]) for i in range(2)))
        reconstructed=[inverse(w,p) for w,p in zip(storage,materials)]
        maxima['max_constitutive_head_error_m']=max(maxima['max_constitutive_head_error_m'],max(abs(a-b) for a,b in zip(reconstructed,pressures)))
        k=[reference(h,p)['conductivity_'+axis] for h,p in zip(reconstructed,materials)]
        q=series_conductance(*k,axis)*(heads[0]-heads[1])
        maxima['max_darcy_flow_error_m3_day']=max(maxima['max_darcy_flow_error_m3_day'],abs(raw['flow'][j][1]-q))
        error=max(error,max(abs(a-b) for a,b in zip(heads,fine[j])))
        domain=domain and max(pressures)<-.0001
        bounds=bounds and all(min(heads0)-1e-8<=h<=max(heads0)+1e-8 for h in heads)
        activity=max(activity,max(abs(a-b) for a,b in zip(heads,heads0)))
    criteria={key:value<=LIMITS[key] for key,value in maxima.items()}
    criteria.update(strictly_unsaturated=domain,head_bounds=bounds,nontrivial_state_change=activity>=.01)
    return dict(passed=all(criteria.values()),criteria=criteria,maxima=maxima,limits=LIMITS,
                max_continuous_head_error_m=error,max_state_change_m=activity,
                axis=axis,layer_b=layer_b,steps=steps,duration_days=duration,raw=raw,
                rk4_reference=dict(steps_per_duration=[2048,4096],heads_coarse=coarse,heads_fine=fine),
                initial_materials=materials,initial_pressure_m=pressure,elevation_m=elevation,
                scope='Strictly unsaturated orthogonal nonlinear two-cell control only; no saturation crossing, skew faces or FEM equivalence',
                material_sha256=sha256(MATERIAL),connector_sha256=sha256(CONNECTOR),
                reference_adapter_sha256=sha256(__file__),runner_sha256=sha256(Path(__file__).with_name('a1_pair.py')),
                binary_sha256=sha256(BINARY),model_sha256=sha256(model))

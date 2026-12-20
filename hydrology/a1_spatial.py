"""Sealed saturated orthogonal-grid accuracy controls for the optional A1 JSON."""
import math
from pathlib import Path

from hydrology.a1_material import DEFAULT,reference
from hydrology.a1_pair import MATERIAL,CONNECTOR,series_conductance
from hydrology.column import ROOT,ENGINE,BINARY,run_engine
from validation.reference_history import sha256

LIMITS=dict(max_native_BE_head_error_m=1e-8,max_global_storage_residual_m3=1e-10,
            max_endpoint_cell_ledger_residual_m3=1e-9,max_RK4_resolution_difference_m=1e-7)


def eigenmode(contrast):
    """First nonconstant Neumann mode on [0,1], interface at 1/2, K_left=1.

    Dimensionless u=k_left; decay rate is K_left*u^2/Ss. Interface continuity
    determines the eigenvalue; flux continuity determines the right amplitude.
    """
    if isinstance(contrast,bool) or not isinstance(contrast,(int,float)) or not math.isfinite(contrast) or not .1<=contrast<=1:
        raise ValueError('Eigenmode contrast must lie in [0.1,1].')
    root=math.pi
    if contrast!=1:
        r=math.sqrt(contrast)
        def determinant(u):
            return math.sin(u/2)*math.cos(u/(2*r))+r*math.cos(u/2)*math.sin(u/(2*r))
        left=1e-6;fl=determinant(left)
        for i in range(1,4097):
            right=i*math.pi/512;fr=determinant(right)
            if fl*fr<0:break
            left,fl=right,fr
        else:raise ValueError('Could not bracket first nonconstant interface mode.')
        for _ in range(80):
            mid=(left+right)/2;fm=determinant(mid)
            if fl*fm<=0:right=mid
            else:left,fl=mid,fm
        root=(left+right)/2
    right_wave=root/math.sqrt(contrast)
    amplitude=-math.sin(root/2)/(math.sqrt(contrast)*math.sin(right_wave/2))
    scale=max(1.,abs(amplitude))
    return dict(left_wave=root,right_wave=right_wave,left_amplitude=1/scale,right_amplitude=amplitude/scale)


def mode_average(a,b,mode):
    if not 0<=a<b<=1:raise ValueError('Mode interval must lie within [0,1].')
    integral=0.
    if a<.5:
        hi=min(b,.5);k=mode['left_wave']
        integral+=mode['left_amplitude']*(math.sin(k*hi)-math.sin(k*a))/k
    if b>.5:
        lo=max(a,.5);k=mode['right_wave']
        integral+=mode['right_amplitude']*(math.sin(k*(1-lo))-math.sin(k*(1-b)))/k
    return integral/(b-a)


def backward_euler(previous,capacities,conductances,dt):
    """Independent tridiagonal solve, no native Jacobian or output flow input."""
    n=len(previous);diag=[];rhs=[];upper=[]
    for i in range(n):
        left=conductances[i-1] if i else 0.
        right=conductances[i] if i<n-1 else 0.
        diagonal=capacities[i]/dt+left+right;value=capacities[i]/dt*previous[i]
        if i:
            factor=-left/diag[-1]
            diagonal-=factor*upper[-1];value-=factor*rhs[-1]
        diag.append(diagonal);rhs.append(value);upper.append(-right)
    result=[0.]*n
    for i in reversed(range(n)):
        result[i]=(rhs[i]-(upper[i]*result[i+1] if i<n-1 else 0))/diag[i]
    return result


def rk4(times,initial,capacities,conductances,max_step):
    """Semidiscrete linear-grid reference; lands exactly at observation times."""
    def rate(heads):
        changes=[0.]*len(heads)
        for i,g in enumerate(conductances):
            q=g*(heads[i]-heads[i+1]);changes[i]-=q;changes[i+1]+=q
        return [d/c for d,c in zip(changes,capacities)]
    values=list(initial);result=[list(values)]
    for previous,target in zip(times,times[1:]):
        count=max(1,math.ceil((target-previous)/max_step));dt=(target-previous)/count
        for _ in range(count):
            k1=rate(values);k2=rate([h+dt*k/2 for h,k in zip(values,k1)])
            k3=rate([h+dt*k/2 for h,k in zip(values,k2)]);k4=rate([h+dt*k for h,k in zip(values,k3)])
            values=[h+dt*(a+2*b+2*c+d)/6 for h,a,b,c,d in zip(values,k1,k2,k3,k4)]
        result.append(list(values))
    return result


def trial(folder,axis='x',contrast=1.,cells=8):
    if axis not in ('x','y') or isinstance(cells,bool) or not isinstance(cells,int) or not 4<=cells<=64 or cells%2:
        raise ValueError('Use x/y and an even 4–64-cell grid.')
    mode=eigenmode(contrast);dx=1/cells;steps=cells*cells
    material=[dict(DEFAULT,aniso_ratio=3.,layer_multiplier=(1 if i<cells//2 else contrast)) for i in range(cells)]
    k=[reference(1,p)['conductivity_'+axis] for p in material]
    rate=k[0]*mode['left_wave']**2/DEFAULT['specific_storage'];duration=1/rate
    conductance=[series_conductance(a,b,axis,distances=(dx/2,dx/2)) for a,b in zip(k,k[1:])]
    capacity=[dx*p['specific_storage'] for p in material]
    average=[mode_average(i*dx,(i+1)*dx,mode) for i in range(cells)]
    initial_head=[2+.1*v for v in average]
    elevation=[0. if axis=='x' else (i+.5)*dx for i in range(cells)]
    initial=[dx*reference(h-z,p)['water_content'] for h,z,p in zip(initial_head,elevation,material)]
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',
           f'addtemplate;filename={MATERIAL}',f'addtemplate;filename={CONNECTOR}']
    for i,p in enumerate(material):
        fields=dict(p,area=1,depth=dx,centroid_elevation=elevation[i],initial_water_content=initial[i]/dx)
        lines.append(f'create block;type=A1 Reference Soil,name=Cell{i},'+','.join(f'{key}={v:.17g}' for key,v in fields.items()))
        for q in ('Storage','head','pressure_head'):
            lines.append(f'create observation;type=Observation,name={q}_{i},object=Cell{i},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    for i in range(cells-1):
        lines.append(f'create link;type=A1 Axis Series Diagnostic,from=Cell{i},to=Cell{i+1},name=Face{i},direction_x={int(axis=="x")},face_area=1,distance_s={dx/2:.17g},distance_e={dx/2:.17g}')
        lines.append(f'create observation;type=Observation,name=flow_{i},object=Face{i},expression=flow,observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=duration,initial_time_step=duration/steps,
                  max_timestep_increase_factor=1,minimum_timestep=1e-10,nr_tolerance=1e-12,
                  nr_block_tolerance=1e-12,update_jacobian_every_iteration='Yes',maximum_time_allowed=120,
                  make_timeseries_uniform='No',record_results='No',alloutputfile='',observed_outputfile='observations.csv',
                  write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={key},value={v}' for key,v in settings.items())
    model=folder/'grid.ohq';model.write_text('\n'.join(lines)+'\n');raw=run_engine(folder,model)
    times=[t/24 for t,v in raw['head_0']]
    if abs(times[0])>1e-12 or abs(times[-1]-duration)>1e-10 or any([t/24 for t,v in a]!=times for a in raw.values()):
        raise ValueError('Incomplete or misaligned grid output.')
    initial_observed={}
    for i in range(cells):
        initial_observed.update({f'Storage_{i}':initial[i],f'head_{i}':initial_head[i],f'pressure_head_{i}':initial_head[i]-elevation[i]})
    for i in range(cells-1):initial_observed[f'flow_{i}']=conductance[i]*(initial_head[i]-initial_head[i+1])
    placeholders=all(a[0][1]==0 for a in raw.values())
    for name,value in initial_observed.items():
        if not placeholders and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected grid initial observation.')
        raw[name][0]=(0.,value)
    reference_coarse=rk4(times,initial_head,capacity,conductance,duration/(4*steps))
    reference_fine=rk4(times,initial_head,capacity,conductance,duration/(8*steps))
    maxima={key:0. for key in LIMITS};ledger=[0.]*cells;discrete=list(initial_head)
    spatial_error=0.;native_time_error=0.;native_continuum_error=0.;bounds=True;saturated=True;flow_error=0.
    for index,t in enumerate(times):
        if index:
            dt=t-times[index-1];discrete=backward_euler(discrete,capacity,conductance,dt)
            for i in range(cells-1):
                exchange=dt*raw[f'flow_{i}'][index][1];ledger[i]-=exchange;ledger[i+1]+=exchange
        heads=[raw[f'head_{i}'][index][1] for i in range(cells)]
        storage=[raw[f'Storage_{i}'][index][1] for i in range(cells)]
        exact=[2+.1*v*math.exp(-rate*t) for v in average]
        maxima['max_native_BE_head_error_m']=max(maxima['max_native_BE_head_error_m'],max(abs(a-b) for a,b in zip(heads,discrete)))
        maxima['max_global_storage_residual_m3']=max(maxima['max_global_storage_residual_m3'],abs(math.fsum(storage)-math.fsum(initial)))
        maxima['max_endpoint_cell_ledger_residual_m3']=max(maxima['max_endpoint_cell_ledger_residual_m3'],max(abs(a-b-c) for a,b,c in zip(storage,initial,ledger)))
        maxima['max_RK4_resolution_difference_m']=max(maxima['max_RK4_resolution_difference_m'],max(abs(a-b) for a,b in zip(reference_coarse[index],reference_fine[index])))
        spatial_error=max(spatial_error,max(abs(a-b) for a,b in zip(reference_fine[index],exact)))
        native_time_error=max(native_time_error,max(abs(a-b) for a,b in zip(heads,reference_fine[index])))
        native_continuum_error=max(native_continuum_error,max(abs(a-b) for a,b in zip(heads,exact)))
        bounds=bounds and min(heads)>=min(initial_head)-1e-8 and max(heads)<=max(initial_head)+1e-8
        saturated=saturated and min(raw[f'pressure_head_{i}'][index][1] for i in range(cells))>0
        flow_error=max(flow_error,max(abs(raw[f'flow_{i}'][index][1]-conductance[i]*(heads[i]-heads[i+1])) for i in range(cells-1)))
    criteria={key:value<=LIMITS[key] for key,value in maxima.items()};criteria.update(head_bounds=bounds,saturated=saturated)
    return dict(passed=all(criteria.values()),criteria=criteria,maxima=maxima,limits=LIMITS,
                max_spatial_head_error_m=spatial_error,max_native_time_head_error_m=native_time_error,
                max_native_continuum_head_error_m=native_continuum_error,max_darcy_flow_error_m3_day=flow_error,
                axis=axis,contrast=contrast,cells=cells,steps=steps,duration_days=duration,
                mode=mode,rate_per_day=rate,raw=raw,
                scope='Saturated orthogonal 1D spatial diagnostic; no skew, saturation crossing or full A1 equivalence',
                material_sha256=sha256(MATERIAL),connector_sha256=sha256(CONNECTOR),adapter_sha256=sha256(__file__),
                binary_sha256=sha256(BINARY),model_sha256=sha256(model))

"""Strictly unsaturated steady-throughflow spatial and hydrostatic controls."""
from bisect import bisect_right
import math
from pathlib import Path

from hydrology.a1_material import DEFAULT,reference
from hydrology.a1_pair import MATERIAL,CONNECTOR,series_conductance
from hydrology.a1_transition import EXCHANGE
from hydrology.column import ENGINE,BINARY,run_engine
from validation.reference_history import sha256

P=dict(DEFAULT,aniso_ratio=3.)
LIMITS=dict(max_native_discrete_head_error_m=1e-8,max_reference_head_resolution_difference_m=1e-8,
            max_global_mass_residual_m3=1e-10,max_cell_endpoint_ledger_residual_m3=1e-9,
            max_internal_flow_mismatch_m3_day=1e-9,max_vertical_head_drift_m=1e-8)


def conductivity(h,axis,multiplier=1.):
    return reference(h,dict(P,layer_multiplier=multiplier))['conductivity_'+axis]


class Kirchhoff:
    """Continuous horizontal steady solution from monotone K(h) integration."""
    def __init__(self,contrast,panels=16384):
        if (isinstance(contrast,bool) or not isinstance(contrast,(int,float)) or not math.isfinite(contrast)
                or contrast<=0 or isinstance(panels,bool) or not isinstance(panels,int) or panels<64):
            raise ValueError('Use a positive contrast and at least 64 quadrature panels.')
        self.contrast=contrast;self.left=-.4;self.right=-.2
        self.heads=[self.left];self.integrals=[0.];total=0.;correction=0.
        for i in range(panels):
            a=self.left+(self.right-self.left)*i/panels;b=self.left+(self.right-self.left)*(i+1)/panels
            change=(conductivity(a,'x')+4*conductivity((a+b)/2,'x')+conductivity(b,'x'))*(b-a)/6
            adjusted=change-correction;new=total+adjusted;correction=(new-total)-adjusted;total=new
            self.heads.append(b);self.integrals.append(total)
        self.resistance=.5+.5/contrast;self.flow=-total/self.resistance

    def pressure(self,x):
        if not math.isfinite(x) or not 0<=x<=1:raise ValueError('Coordinate outside [0,1].')
        target=self.integrals[-1]*(min(x,.5)+max(x-.5,0)/self.contrast)/self.resistance
        index=bisect_right(self.integrals,target)
        if index==len(self.integrals):return self.right
        if index==0:return self.left
        a,b=self.integrals[index-1:index+1];h0,h1=self.heads[index-1:index+1]
        return h0+(h1-h0)*(target-a)/(b-a)


def steady_shoot(left,right,positions,k,flow_estimate):
    """Independent constant-flux shooting for a monotone series network.

    k(node,head) is positive and nondecreasing in head. Nodes include both fixed
    boundaries. Nested bisection solves each face then the common flux magnitude.
    """
    if not left<right or len(positions)<3 or any(b<=a for a,b in zip(positions,positions[1:])) or not flow_estimate<0:
        raise ValueError('Shooting requires increasing nodes/heads and negative directed flow.')
    def propagate(magnitude):
        heads=[left]
        for j in range(1,len(positions)):
            h=heads[-1];half=(positions[j]-positions[j-1])/2;ks=k(j-1,h)
            def flow(target):return (target-h)/(half/ks+half/k(j,target))
            if flow(right)<magnitude:return None
            lo,hi=h,right
            for _ in range(55):
                mid=(lo+hi)/2
                if flow(mid)<magnitude:lo=mid
                else:hi=mid
            heads.append((lo+hi)/2)
        return heads
    lo=0.;hi=2*abs(flow_estimate)
    for _ in range(16):
        if propagate(hi) is None:break
        hi*=2
    else:raise ValueError('Could not bracket the discrete steady flow.')
    for _ in range(65):
        mid=(lo+hi)/2
        if propagate(mid) is None:hi=mid
        else:lo=mid
    heads=propagate(lo)
    if heads is None:raise ValueError('Failed to recover the bracketed steady state.')
    heads[-1]=right
    return heads,-lo


def trial(folder,axis='x',contrast=1.,cells=8):
    if (axis not in ('x','y') or isinstance(cells,bool) or not isinstance(cells,int) or not 4<=cells<=64 or cells%2
            or isinstance(contrast,bool) or not isinstance(contrast,(float,int)) or not math.isfinite(contrast) or contrast<=0):
        raise ValueError('Use x/y, an even 4–64 interior-node grid and positive contrast.')
    dx=1/(cells+1);positions=[j*dx for j in range(cells+2)]
    multipliers=[1. if x<.5 else contrast for x in positions]
    continuous=Kirchhoff(contrast,16384) if axis=='x' else None
    coarse=Kirchhoff(contrast,8192) if axis=='x' else None
    if axis=='x':
        pressure,q=steady_shoot(-.4,-.2,positions,lambda j,h:conductivity(h,axis,multipliers[j]),continuous.flow)
        elevation=[0.]*(cells+2);heads=list(pressure)
        target=[continuous.pressure(x) for x in positions]
        reference_error=max(abs(a-coarse.pressure(x)) for a,x in zip(target,positions))
    else:
        elevation=list(positions);heads=[-.1]*(cells+2);pressure=[h-z for h,z in zip(heads,elevation)]
        q=0.;target=list(heads);reference_error=0.
    material=[dict(P,layer_multiplier=v) for v in multipliers]
    kval=[conductivity(h,axis,m) for h,m in zip(pressure,multipliers)]
    conductance=[series_conductance(a,b,axis,distances=(dx/2,dx/2)) for a,b in zip(kval,kval[1:])]
    expected_flux=[g*(a-b) for g,a,b in zip(conductance,heads,heads[1:])]
    if max(abs(f-q) for f in expected_flux)>1e-10:raise ValueError('Independent shooting residual exceeds its preflight guard.')
    initial=[10.]+[dx*reference(h,p)['water_content'] for h,p in zip(pressure[1:-1],material[1:-1])]+[10.]
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',f'addtemplate;filename={MATERIAL}',
           f'addtemplate;filename={CONNECTOR}',f'addtemplate;filename={EXCHANGE}']
    for j in range(cells+2):
        if j in (0,cells+1):
            r=reference(pressure[j],material[j])
            lines.append(f'create block;type=A1 Exchange Bath Diagnostic,name=Node{j},head={heads[j]:.17g},conductivity_x={r["conductivity_x"]:.17g},conductivity_y={r["conductivity_y"]:.17g}')
        else:
            fields=dict(material[j],area=1,depth=dx,centroid_elevation=elevation[j],initial_water_content=initial[j]/dx)
            lines.append(f'create block;type=A1 Reference Soil,name=Node{j},'+','.join(f'{key}={value:.17g}' for key,value in fields.items()))
        for quantity in ('Storage','head'):
            lines.append(f'create observation;type=Observation,name={quantity}_{j},object=Node{j},expression={quantity},observed_data=,error_structure=normal,error_standard_deviation=1')
        if j not in (0,cells+1):
            lines.append(f'create observation;type=Observation,name=pressure_{j},object=Node{j},expression=pressure_head,observed_data=,error_structure=normal,error_standard_deviation=1')
    for j in range(cells+1):
        lines.append(f'create link;type=A1 Axis Series Diagnostic,from=Node{j},to=Node{j+1},name=Face{j},direction_x={int(axis=="x")},face_area=1,distance_s={dx/2:.17g},distance_e={dx/2:.17g}')
        lines.append(f'create observation;type=Observation,name=flow_{j},object=Face{j},expression=flow,observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=1,initial_time_step=.1,max_timestep_increase_factor=1,
                  minimum_timestep=1e-10,nr_tolerance=1e-12,nr_block_tolerance=1e-12,update_jacobian_every_iteration='Yes',
                  maximum_time_allowed=120,make_timeseries_uniform='No',record_results='No',alloutputfile='',
                  observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={key},value={value}' for key,value in settings.items())
    model=folder/'steady.ohq';model.write_text('\n'.join(lines)+'\n');raw=run_engine(folder,model)
    times=[t/24 for t,v in raw['head_0']]
    if abs(times[0])>1e-12 or abs(times[-1]-1)>1e-10 or any([t/24 for t,v in r]!=times for r in raw.values()):
        raise ValueError('Incomplete or misaligned steady-grid output.')
    initial_obs={}
    for j in range(cells+2):
        initial_obs.update({f'Storage_{j}':initial[j],f'head_{j}':heads[j]})
        if j not in (0,cells+1):initial_obs[f'pressure_{j}']=pressure[j]
    for j,value in enumerate(expected_flux):initial_obs[f'flow_{j}']=value
    placeholder=all(values[0][1]==0 for values in raw.values())
    for name,value in initial_obs.items():
        if not placeholder and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected steady-grid initial observation.')
        raw[name][0]=(0.,value)
    maxima={key:0. for key in LIMITS};maxima['max_reference_head_resolution_difference_m']=reference_error
    ledger=[0.]*(cells+2);spatial_error=0.;flux_relative_error=0.;unsaturated=True
    for i,t in enumerate(times):
        if i:
            dt=t-times[i-1]
            for j in range(cells+1):
                exchange=dt*raw[f'flow_{j}'][i][1];ledger[j]-=exchange;ledger[j+1]+=exchange
        storage=[raw[f'Storage_{j}'][i][1] for j in range(cells+2)]
        native=[raw[f'head_{j}'][i][1] for j in range(cells+2)]
        maxima['max_native_discrete_head_error_m']=max(maxima['max_native_discrete_head_error_m'],max(abs(a-b) for a,b in zip(native,heads)))
        maxima['max_global_mass_residual_m3']=max(maxima['max_global_mass_residual_m3'],abs(math.fsum(storage)-math.fsum(initial)))
        maxima['max_cell_endpoint_ledger_residual_m3']=max(maxima['max_cell_endpoint_ledger_residual_m3'],max(abs(a-b-c) for a,b,c in zip(storage,initial,ledger)))
        maxima['max_internal_flow_mismatch_m3_day']=max(maxima['max_internal_flow_mismatch_m3_day'],max(abs(raw[f'flow_{j}'][i][1]-q) for j in range(cells+1)))
        spatial_error=max(spatial_error,max(abs(a-b) for a,b in zip(native,target)))
        unsaturated=unsaturated and max(raw[f'pressure_{j}'][i][1] for j in range(1,cells+1))<0
        if axis=='y':maxima['max_vertical_head_drift_m']=max(maxima['max_vertical_head_drift_m'],max(abs(h+.1) for h in native))
        else:flux_relative_error=max(flux_relative_error,max(abs(raw[f'flow_{j}'][i][1]-continuous.flow)/abs(continuous.flow) for j in range(cells+1)))
    criteria={key:value<=LIMITS[key] for key,value in maxima.items()};criteria['strictly_unsaturated']=unsaturated
    return dict(passed=all(criteria.values()),criteria=criteria,maxima=maxima,limits=LIMITS,
                axis=axis,contrast=contrast,cells=cells,dx_m=dx,discrete_flow_m3_day=q,
                continuous_flow_m3_day=(continuous.flow if continuous else 0.),max_head_spatial_error_m=spatial_error,
                max_flux_relative_error=flux_relative_error,positions_m=positions,discrete_initial_heads_m=heads,
                continuous_heads_m=target,raw=raw,
                scope='Unsaturated nodal steady-throughflow/hydrostatic spatial diagnostic, not transient wetting-front/skew/full-A1 validation',
                material_sha256=sha256(MATERIAL),connector_sha256=sha256(CONNECTOR),exchange_sha256=sha256(EXCHANGE),
                adapter_sha256=sha256(__file__),binary_sha256=sha256(BINARY),model_sha256=sha256(model))

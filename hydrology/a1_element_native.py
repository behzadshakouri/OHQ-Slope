"""Frozen native JSON element arithmetic; no applied flow or Soil evolution."""
import copy
import json
import math
from pathlib import Path

from hydrology.column import ROOT,ENGINE,BINARY,run_engine
from validation.reference_history import sha256,write_json

TEMPLATE=ROOT/'components/a1_element_probe.json'
FIELDS=dict(constant=(0.,0.,10.),horizontal=(1.,0.,10.),vertical=(0.,1.,10.),mixed=(.3,-.2,10.))
PATTERNS=('uniform','spatial')


def components(geometry):
    seed=json.loads(TEMPLATE.read_text());result={};incidence=[[] for _ in geometry['nodes_m']]
    if not 1<=len(incidence)<=300:raise ValueError('Preserve the300-node bound.')
    for e,element in enumerate(geometry['elements']):
        if len(set(element['nodes']))!=3:raise ValueError('Three distinct vertices required.')
        for node in element['nodes']:incidence[node].append(e)
        link=copy.deepcopy(seed['A1 Element Probe Edge'])
        link[f'tri_probe_{e}']=dict(type='expression',expression='conductivity_y.s+conductivity_y.e',unit='m/day')
        link['element_conductivity']=dict(type='expression',expression=f'tri_mean_{e}.s',unit='m/day')
        result[f'A1 Element Edge {e}']=link
    for node,triangles in enumerate(incidence):
        if not triangles:raise ValueError('No isolated frozen nodes.')
        block=copy.deepcopy(seed['A1 Element Probe Node'])
        for e in triangles:block[f'tri_mean_{e}']=dict(type='expression',expression=f'(2*tri_probe_{e}.v-conductivity_y)/3',unit='m/day')
        result[f'A1 Element Node {node}']=block
    return result


def inputs(geometry,variant,field,pattern,nodal_conductivity=None):
    if field not in FIELDS or pattern not in PATTERNS:raise ValueError('Explicit frozen field/conductivity pattern required.')
    x,z=zip(*geometry['nodes_m']);xmin,xmax=min(x),max(x);zmax=max(z);base=variant['regions'][0]['native_material']['K_sat_original']
    if nodal_conductivity is None:
        nodal_conductivity=[base*(1. if pattern=='uniform' else .5+.3*(a-xmin)/(xmax-xmin)+.2*b/zmax) for a,b in geometry['nodes_m']]
    if len(nodal_conductivity)!=len(x) or any(not math.isfinite(k) or k<=0 for k in nodal_conductivity):raise ValueError('One positive finite conductivity per node required.')
    a,b,c=FIELDS[field];heads=[a*x+b*z+c for x,z in geometry['nodes_m']]
    ka=variant['regions'][0]['native_material']['aniso_ratio']
    if any(r['native_material']['aniso_ratio']!=ka for r in variant['regions']):raise ValueError('Source anisotropy must be common to all layers.')
    return heads,list(nodal_conductivity),ka


def trial(folder,geometry,variant,field,pattern='uniform',nodal_conductivity=None):
    heads,k,ka=inputs(geometry,variant,field,pattern,nodal_conductivity);template=components(geometry)
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False);component_file=folder/'element_probes.json';write_json(component_file,template)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',f'addtemplate;filename={component_file}'];edges=[];means=[]
    def observe(name,obj,quantity):lines.append(f'create observation;type=Observation,name={name},object={obj},expression={quantity},observed_data=,error_structure=normal,error_standard_deviation=1')
    for i,(head,conductivity) in enumerate(zip(heads,k)):
        lines.append(f'create block;type=A1 Element Node {i},name=Node{i},head={head:.17g},conductivity_y={conductivity:.17g},aniso_ratio={ka:.17g}')
        observe(f'head_{i}',f'Node{i}','head');observe(f'storage_{i}',f'Node{i}','Storage')
    for e,element in enumerate(geometry['elements']):
        ids=element['nodes'];mean=math.fsum(k[i] for i in ids)/3;mult=variant['regions'][element['material_region_id']]['native_material']['layer_multiplier']
        for node in ids:
            observe(f'mean_{e}_{node}',f'Node{node}',f'tri_mean_{e}');means.append((e,node,mean))
        for local_i,local_j in ((0,1),(1,2),(2,0)):
            a,b=ids[local_i],ids[local_j];sx=element['area_m2']*element['gradient_x'][local_i]*element['gradient_x'][local_j];sz=element['area_m2']*element['gradient_z'][local_i]*element['gradient_z'][local_j];i=len(edges)
            lines.append(f'create link;type=A1 Element Edge {e},name=Edge{i},from=Node{a},to=Node{b},shape_x={sx:.17g},shape_z={sz:.17g},layer_multiplier={mult:.17g}')
            for quantity in ('element_conductivity','transmissibility','algebraic_flux'):observe(f'{quantity}_{i}',f'Edge{i}',quantity)
            coefficient=-mult*mean*(ka*sx+sz);wrong=-mult*(k[a]+k[b])/2*(ka*sx+sz)
            edges.append(dict(nodes=[a,b],triangle=e,mean=mean,coefficient_m2_day=coefficient,flux_m3_day=coefficient*(heads[a]-heads[b]),endpoint_only_coefficient_m2_day=wrong))
    settings=dict(simulation_start_time=0,simulation_end_time=1e-6,initial_time_step=1e-6,max_timestep_increase_factor=1,minimum_timestep=1e-10,nr_tolerance=1e-12,maximum_time_allowed=120,make_timeseries_uniform='No',record_results='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={key},value={value}' for key,value in settings.items())
    model=folder/'element_frozen.ohq';model.write_text('\n'.join(lines)+'\n');raw=run_engine(folder,model)
    if len(raw)!=2*len(heads)+len(means)+3*len(edges) or any(not v or abs(v[-1][0]-24e-6)>1e-10 for v in raw.values()) or any(not math.isfinite(x) for v in raw.values() for t,x in v):raise ValueError('Incomplete/non-finite frozen element observations.')
    errors=dict(triangle_mean_m_day=0.,transmissibility_m2_day=0.,edge_flux_m3_day=0.,nodal_residual_m3_day=0.,head_drift_m=0.,anchor_storage_drift_m3=0.)
    for e,node,mean in means:errors['triangle_mean_m_day']=max(errors['triangle_mean_m_day'],abs(raw[f'mean_{e}_{node}'][-1][1]-mean))
    native_residual=[0.]*len(heads);independent=[0.]*len(heads)
    # Independent weak-form nodal residual from element gradients, not edge accumulation.
    for element in geometry['elements']:
        ids=element['nodes'];mult=variant['regions'][element['material_region_id']]['native_material']['layer_multiplier'];ke=mult*math.fsum(k[i] for i in ids)/3
        gx=math.fsum(element['gradient_x'][j]*heads[node] for j,node in enumerate(ids));gz=math.fsum(element['gradient_z'][j]*heads[node] for j,node in enumerate(ids))
        for j,node in enumerate(ids):independent[node]+=element['area_m2']*ke*(ka*element['gradient_x'][j]*gx+element['gradient_z'][j]*gz)
    for i,edge in enumerate(edges):
        a,b=edge['nodes'];q=raw[f'algebraic_flux_{i}'][-1][1];native_residual[a]+=q;native_residual[b]-=q
        errors['triangle_mean_m_day']=max(errors['triangle_mean_m_day'],abs(raw[f'element_conductivity_{i}'][-1][1]-edge['mean']))
        errors['transmissibility_m2_day']=max(errors['transmissibility_m2_day'],abs(raw[f'transmissibility_{i}'][-1][1]-edge['coefficient_m2_day']))
        errors['edge_flux_m3_day']=max(errors['edge_flux_m3_day'],abs(q-edge['flux_m3_day']))
    errors['nodal_residual_m3_day']=max(abs(a-b) for a,b in zip(native_residual,independent))
    errors['head_drift_m']=max(abs(raw[f'head_{i}'][-1][1]-h) for i,h in enumerate(heads));errors['anchor_storage_drift_m3']=max(abs(raw[f'storage_{i}'][-1][1]-1) for i in range(len(heads)))
    limits=dict(triangle_mean_m_day=1e-10,transmissibility_m2_day=1e-9,edge_flux_m3_day=1e-8,nodal_residual_m3_day=1e-8,head_drift_m=1e-10,anchor_storage_drift_m3=1e-12);criteria={key:value<=limits[key] for key,value in errors.items()}
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,field=field,conductivity_pattern=pattern,nodes=len(heads),triangles=len(geometry['elements']),edges=len(edges),nodal_conductivities_m_day=k,
                native_residual_m3_day=native_residual,independent_residual_m3_day=independent,max_endpoint_only_coefficient_error_m2_day=max(abs(e['endpoint_only_coefficient_m2_day']-e['coefficient_m2_day']) for e in edges),negative_edge_coefficients=sum(e['coefficient_m2_day']<0 for e in edges),raw=raw,
                scope='Frozen native element/three-node mean only; applied flow=0, no evolving Soil or physical validation',
                seed_template_sha256=sha256(TEMPLATE),generated_template_sha256=sha256(component_file),adapter_sha256=sha256(__file__),geometry_adapter_sha256=sha256(Path(__file__).with_name('a1_elements.py')),model_sha256=sha256(model),binary_sha256=sha256(BINARY))

"""Research real-Soil element profile; production pin is never changed."""
import copy
import json
import math
from pathlib import Path

from hydrology.a1_element_native import components
from hydrology.a1_elements import operator
from hydrology.a1_material import reference,TEMPLATE as MATERIAL
from validation.reference_history import write_json


def render(folder,source,geometry,variant,*,heads=None,observations=(),settings_override=None,candidate=True,pressure_domain='saturated',derivative_reference=None):
    folder=Path(folder).resolve();template=components(geometry)
    heads=[10.]*len(geometry['nodes_m']) if heads is None else list(heads)
    if len(heads)!=len(geometry['nodes_m']):raise ValueError('One initial head per node required.')
    if pressure_domain not in ('saturated','unsaturated'):raise ValueError('Explicit pressure domain required.')
    if pressure_domain=='unsaturated' and (not candidate or derivative_reference is None):raise ValueError('Unsaturated profile requires candidate Full and an independent derivative payload.')
    original=json.loads(MATERIAL.read_text())['A1 Reference Soil'];material=dict(variant['regions'][0]['native_material'],layer_multiplier=1.)
    if any(dict(r['native_material'],layer_multiplier=1.)!=material for r in variant['regions']):raise ValueError('Source nodal material constants must be common; triangle multipliers are separate.')
    for i in range(len(geometry['nodes_m'])):
        name=f'A1 Element Node {i}';node=copy.deepcopy(original)
        node.update({k:v for k,v in template[name].items() if k.startswith('tri_mean_')});node['description']='Candidate source-element Soil node with physical lumped volume'
        template[name]=node
    for e in range(len(geometry['elements'])):template[f'A1 Element Edge {e}']['flow']=dict(type='expression',expression='algebraic_flux',unit='m^3/day',applylimit='true')
    file=folder/'element_soil_components.json';write_json(file,template)
    lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={file}'];storage=[]
    for i,((x,z),volume) in enumerate(zip(geometry['nodes_m'],geometry['lumped_volume_m3'])):
        if not isinstance(heads[i],(int,float)) or not math.isfinite(heads[i]):raise ValueError('Finite physical head required.')
        if pressure_domain=='saturated' and heads[i]-z<=1:raise ValueError('Keep positive pressure far from constitutive switches.')
        if pressure_domain=='unsaturated' and not -5<heads[i]-z<-.05:raise ValueError('Keep strictly unsaturated pressure in(-5,-0.05)m.')
        water=reference(heads[i]-z,material)['water_content'];storage.append(volume*water)
        values=dict(material,area=volume,depth=1,centroid_elevation=z,initial_water_content=water)
        lines.append(f'create block;type=A1 Element Node {i},name=Node{i},'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
    for e,element in enumerate(geometry['elements']):
        ids=element['nodes'];mult=variant['regions'][element['material_region_id']]['native_material']['layer_multiplier']
        for local,(i,j) in enumerate(((0,1),(1,2),(2,0))):
            sx=element['area_m2']*element['gradient_x'][i]*element['gradient_x'][j];sz=element['area_m2']*element['gradient_z'][i]*element['gradient_z'][j]
            lines.append(f'create link;type=A1 Element Edge {e},name=Edge{e}_{local},from=Node{ids[i]},to=Node{ids[j]},shape_x={sx:.17g},shape_z={sz:.17g},layer_multiplier={mult:.17g}')
    lines.extend(observations)
    settings=dict(simulation_start_time=0,simulation_end_time=1/86400,initial_time_step=1/86400,nr_tolerance=1e-12,n_threads=1,make_timeseries_uniform='No',record_results='No',write_solution_details='No',water_jacobian_assembly='Full',maximum_time_allowed=120)
    if not candidate:settings.pop('water_jacobian_assembly')
    settings.update(settings_override or {})
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'element_soil.ohq';model.write_text('\n'.join(lines)+'\n')
    n=len(storage)
    if pressure_domain=='saturated':
        result=operator(geometry,variant);c=result['capacity_m2'];matrix=result['stiffness_m2_day']
        expected=[[matrix[i][j]/c[j] for j in range(n)] for i in range(n)]
        initial=dict(storage_m3=storage,capacity_m2=c,head_m=10. if all(h==10. for h in heads) else heads,head_operator_per_day=result['head_operator_per_day'],stiffness_m2_day=matrix)
    else:
        payload=derivative_reference
        if (len(payload['storage_m3'])!=n or max(abs(a-b) for a,b in zip(payload['storage_m3'],storage))>1e-12
                or len(payload['head_m'])!=n or max(abs(a-b) for a,b in zip(payload['head_m'],heads))>1e-12):raise ValueError('Independent nonlinear state does not match native initial state.')
        expected=payload['spatial_water_jacobian_per_day'];initial=dict(payload,pressure_domain='unsaturated')
        if len(expected)!=n or any(len(row)!=n for row in expected):raise ValueError('Invalid nonlinear derivative dimensions.')
    tail=' '.join(format(v,'.17g') for v in storage)+'\n'
    if pressure_domain=='unsaturated' or any(h!=10. for h in heads):tail+=' '.join(format(v,'.17g') for v in heads)+'\n'
    (folder/'expected.txt').write_text(str(n)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in expected)+'\n'+tail)
    write_json(folder/'initial.json',initial)
    return model

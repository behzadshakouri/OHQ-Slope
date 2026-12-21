"""Research JSON mixed coordinates; conserved water and rigid head are distinct."""
import json
import math
from pathlib import Path
import shutil

from hydrology.a1_material import reference, validate_material
from hydrology.a1_scaled_water import MU, components as original_components
from hydrology.column import ROOT
from validation.reference_history import write_json

TEMPLATE=ROOT/'components/a1_mixed_pressure_water.json'
HEAD_ORIGIN=10.
HEAD_SCALE=1.
RETENTION_TIME=1.


def reuse_proof():
    old=original_components()['A1 Scaled Reference Soil']
    new=json.loads(TEMPLATE.read_text())['A1 Mixed Water']
    changed={k for k in old if old[k]!=new.get(k)}
    expected={'description','pressure_head','Se','suction_pressure','excess_pressure'}
    if changed!=expected or set(new)-set(old)!={'constitutive_water','constitutive_coordinate'}:
        raise ValueError('Mixed prototype changed an undeclared original soil field.')
    local=json.loads(TEMPLATE.read_text())['A1 Mixed Head']
    fields=('porosity','alpha','n','m','L','residual_saturation','maximum_saturation','specific_storage','K_sat_original','layer_multiplier','aniso_ratio','area','depth','bulk_volume','theta_res','theta_sat','Se','theta','excess_pressure','constitutive_water')
    if any(local[k]!=new[k] for k in fields) or local['retention_inflow']['expression']!='(aux_coordinate.v-constitutive_water/water_scale)/retention_time':
        raise ValueError('Head-local forward law must exactly match soil definitions.')
    return dict(passed=True,head_local_retention=True,matching_forward_fields=list(fields),changed_existing_fields=sorted(changed),added_fields=sorted(set(new)-set(old)),
                physical_water_and_Storage_identical=True,parameters_unchanged=True,
                forward_head_law_replaces_inverse_water_evaluation=True)


def render_scalar(folder,source,material,heads,volumes,dt):
    folder,source=Path(folder).resolve(),Path(source).resolve();p=validate_material(material)
    if len(heads)!=3 or len(volumes)!=3 or any(not math.isfinite(h) or not -5<h<15 for h in heads) or any(not math.isfinite(v) or v<=0 for v in volumes) or not math.isfinite(dt) or dt<=0:
        raise ValueError('Exactly3finite declared scalar pairs and positive volumes/dt required.')
    folder.mkdir(exist_ok=False);proof=reuse_proof();shutil.copy2(TEMPLATE,folder/TEMPLATE.name)
    lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={folder/TEMPLATE.name}']
    water=[]
    for i,(h,v) in enumerate(zip(heads,volumes)):
        r=reference(h,p);water.append(v*r['water_content']);values=dict(p,area=v,depth=1,centroid_elevation=0,initial_water_content=r['water_content'],water_scale=MU)
        lines.append(f'create block;type=A1 Mixed Water,name=Water{i},'+','.join(f'{k}={value:.17g}' for k,value in values.items()))
    for i,(h,v) in enumerate(zip(heads,volumes)):
        values=dict(p,area=v,depth=1,initial_coordinate=HEAD_ORIGIN+h/HEAD_SCALE,head_origin=HEAD_ORIGIN,head_scale=HEAD_SCALE,water_scale=MU,retention_time=RETENTION_TIME)
        lines.append(f'create block;type=A1 Mixed Head,name=Head{i},'+','.join(f'{k}={value:.17g}' for k,value in values.items()))
    for i in range(3):lines.append(f'create link;type=A1 Mixed Probe,name=Probe{i},from=Water{i},to=Head{i}')
    settings=dict(simulation_start_time=0,simulation_end_time=dt,initial_time_step=dt,nr_tolerance=1e-12,nr_block_tolerance=1e-12,n_threads=1,make_timeseries_uniform='No',record_results='No',write_solution_details='No',water_jacobian_assembly='Full',update_jacobian_every_iteration='Yes',water_jacobian_relative_step=1e-8,water_nr_state_tolerance=1e-15,maximum_time_allowed=120)
    lines.extend(f'setvalue;object=system,quantity={k},value={value}' for k,value in settings.items());file=folder/'mixed.ohq';file.write_text('\n'.join(lines)+'\n')
    write_json(folder/'declared.json',dict(material=p,heads_m=heads,volumes_m3=volumes,water_m3=water,dt_day=dt,physical_indices=[0,1,2],rigid_head_indices=[3,4,5],head_origin=HEAD_ORIGIN,head_scale_m=HEAD_SCALE,retention_time_day=RETENTION_TIME,water_scale_m3=MU))
    write_json(folder/'reuse_proof.json',proof);return file


def scalar_residual(eta,past,volumes,material,dt):
    """Independent real-law reconstruction; no inverse head or native evaluation."""
    import numpy as np
    if len(eta)!=6 or len(past)!=6:raise ValueError('Complete6unknown scalar state required.')
    heads=[HEAD_SCALE*(float(u)-HEAD_ORIGIN) for u in eta[3:]]
    constitutive=[v*reference(h,material)['water_content'] for v,h in zip(volumes,heads)]
    return np.array([*((eta[:3]-past[:3])/dt),*((np.array(constitutive)/MU-eta[:3])/RETENTION_TIME)])

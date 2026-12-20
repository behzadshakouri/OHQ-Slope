"""Native frozen A1 point sampling; no transient water flow is enabled."""
import math
from pathlib import Path

from hydrology.a1_tensor_frozen import region_lengths,render_frozen,TEMPLATE
from hydrology.column import run_engine,BINARY
from validation.reference_history import sha256
from validation.polygon_mesh import contains

FIELDS=dict(constant=(0.,0.,10.),layer_vertical=(0.,1.,10.),mixed=(.3,-.2,10.),sign_crossing=(0.,0.,2.13))


def sensor_expressions(mesh,variant):
    records={}
    for name,probe in mesh['probes'].items():
        if not name or not name.isalnum():raise ValueError('Simple alphanumeric sensor identifier required.')
        owners=probe['containing_cells']
        if len(owners)!=1:raise ValueError('Point sampling requires a unique physical owner; no silent averaging.')
        owner=owners[0]
        if not isinstance(owner,int) or not 0<=owner<len(mesh['cells']):raise ValueError('Invalid sensor owner.')
        x,z=probe['position_m']
        if not all(math.isfinite(v) for v in (x,z)):raise ValueError('Finite sensor position required.')
        if not contains(mesh['cells'][owner]['polygon_m'],[x,z]):raise ValueError('Sensor is outside its declared physical owner.')
        lengths=region_lengths(z,variant['regions'])
        resistance='('+'+'.join(f'{length:.17g}/material_{j}' for j,length in enumerate(lengths))+')'
        head=f'(head+gradient_x*({x:.17g}-x_coordinate)+gradient_r*({resistance}-resistance_coordinate))'
        raw=f'(9.81*({head}-{z:.17g}))'
        records[name]=dict(owner_cell=owner,position_m=[x,z],head_expression=head,
                           raw_pressure_expression=raw,clipped_pressure_expression=f'_pos({raw})',
                           region_lengths_m=lengths)
    if not records:raise ValueError('Registered sensors required.')
    return records


def trial(folder,mesh,variant,field):
    if field not in FIELDS:raise ValueError('Unknown point-sampling field.')
    coefficients=FIELDS[field];a,b,c=coefficients;points=sensor_expressions(mesh,variant)
    observations=[]
    for name,point in points.items():
        for quantity,key in [('head','head_expression'),('raw','raw_pressure_expression'),('clipped','clipped_pressure_expression')]:
            observations.append(f'create observation;type=Observation,name=sensor_{quantity}_{name},object=Cell{point["owner_cell"]},expression={point[key]},observed_data=,error_structure=normal,error_standard_deviation=1')
    model,basis,heads=render_frozen(folder,mesh,variant,coefficients,observations)
    raw=run_engine(Path(folder).resolve(),model)
    expected_count=5*len(mesh['cells'])+2*len(basis['faces'])+3*len(points)
    if len(raw)!=expected_count or any(not series or abs(series[-1][0]-24e-6)>1e-10 for series in raw.values()):
        raise ValueError('Incomplete native sensor observations.')
    errors=dict(head_m=0.,raw_pressure_kpa=0.,clipped_pressure_kpa=0.,anchor_head_drift_m=0.)
    results={}
    for name,point in points.items():
        x,z=point['position_m'];r=sum(l/m for l,m in zip(point['region_lengths_m'],basis['multipliers']))
        h=a*x+b*r+c;p=9.81*(h-z)
        expected=dict(head=h,raw=p,clipped=max(p,0.))
        native={key:raw[f'sensor_{key}_{name}'][-1][1] for key in expected}
        if not all(math.isfinite(v) for v in native.values()):raise ValueError('Non-finite sampled pressure.')
        for key,metric in [('head','head_m'),('raw','raw_pressure_kpa'),('clipped','clipped_pressure_kpa')]:
            errors[metric]=max(errors[metric],abs(native[key]-expected[key]))
        cell=point['owner_cell'];cz=mesh['cells'][cell]['centroid_m'][1]
        cell_only_pressure=9.81*(heads[cell]-cz)
        results[name]=dict(owner_cell=cell,position_m=[x,z],reference=expected,native=native,
                           containing_cell_only_pressure_kpa=cell_only_pressure,
                           cell_only_absolute_bias_kpa=abs(cell_only_pressure-p))
    errors['anchor_head_drift_m']=max(abs(raw[f'head_{i}'][-1][1]-h) for i,h in enumerate(heads))
    limits=dict(head_m=1e-8,raw_pressure_kpa=1e-7,clipped_pressure_kpa=1e-7,anchor_head_drift_m=1e-10)
    criteria={k:v<=limits[k] for k,v in errors.items()}
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,sensors=results,
                field=field,coefficients=list(coefficients),scope='Frozen native point interpolation and separate clipping only; no applied flow or physical validation',
                template_sha256=sha256(TEMPLATE),adapter_sha256=sha256(__file__),renderer_sha256=sha256(Path(__file__).with_name('a1_tensor_frozen.py')),
                binary_sha256=sha256(BINARY),model_sha256=sha256(model))

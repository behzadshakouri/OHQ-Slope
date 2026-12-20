"""Material-point bridge for A1 laws; does not render rainfall or slope geometry."""
import json
import math
from pathlib import Path

from hydrology.column import BINARY, ENGINE, ROOT, run_engine
from validation.reference_history import sha256

TEMPLATE=ROOT/'components/a1_reference_soil.json'
DEFAULT=dict(porosity=.43, alpha=2.3544, n=2.7, m=.63, L=.5,
             residual_saturation=.25, maximum_saturation=.92,
             specific_storage=.001, K_sat_original=.24, layer_multiplier=1.,
             aniso_ratio=1.)


def validate_material(material):
    if set(material) != set(DEFAULT):
        raise ValueError('Material fields must exactly match the A1 material contract.')
    if any(isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v)
           for v in material.values()):
        raise ValueError('Material values must be finite numbers.')
    if not (0<material['porosity']<1 and 0<material['residual_saturation']<material['maximum_saturation']<=1
            and material['n']>1 and 0<material['m']<1 and material['L']>=0):
        raise ValueError('Invalid A1 retention parameters.')
    if any(material[k]<=0 for k in ('alpha','specific_storage','K_sat_original','layer_multiplier','aniso_ratio')):
        raise ValueError('A1 material coefficients must be positive.')
    return dict(material)


def from_a1_parameters(parameters, layer_multiplier=1.):
    """Explicit units: external Ks m/h -> OHQ m/day; alpha kPa^-1 -> m^-1."""
    return validate_material(dict(DEFAULT,porosity=parameters['por'],
                                  K_sat_original=24*parameters['Ks'],
                                  aniso_ratio=parameters['Ka'],layer_multiplier=layer_multiplier))


def reference(head_m, material):
    """Forward physical pressure -> retention, total water content and conductivity."""
    p=validate_material(material)
    if isinstance(head_m,bool) or not isinstance(head_m,(float,int)) or not math.isfinite(head_m):
        raise ValueError('Head must be finite.')
    se=(1+(p['alpha']*max(-head_m,0))**p['n'])**(-p['m'])
    theta=p['porosity']*(p['residual_saturation']+(p['maximum_saturation']-p['residual_saturation'])*se)
    water_content=theta+p['specific_storage']*max(head_m,0)
    if se<1e-12 or not 0<water_content<1:
        raise ValueError('State outside the declared material-point numerical domain.')
    ky=p['K_sat_original']*p['layer_multiplier']*se**p['L']*(1-(1-se**(1/p['m']))**p['m'])**2
    return dict(pressure_head=head_m,Se=se,theta=theta,water_content=water_content,
                conductivity_y=ky,conductivity_x=ky*p['aniso_ratio'])


def evaluate(folder, states):
    """Native sealed independent points; compare final observations with forward laws.

    Does not check spatial fluxes, transient capacity iteration or boundary switching.
    Total Storage includes positive-head compressible storage; theta excludes it.
    """
    if not isinstance(states,list) or not 1<=len(states)<=100:
        raise ValueError('Use 1–100 material states.')
    expected=[reference(s['head_m'],s['material']) for s in states]
    folder=Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=False)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',
           f'addtemplate;filename={TEMPLATE}']
    quantities=('pressure_head','Se','theta','water_content','conductivity_y','conductivity_x','Storage')
    for i,(state,ref) in enumerate(zip(states,expected)):
        p=dict(state['material'],area=1,depth=1,initial_water_content=ref['water_content'])
        lines.append(f'create block;type=A1 Reference Soil,name=State{i},'+','.join(f'{k}={v:.17g}' for k,v in p.items()))
        for q in quantities:
            lines.append(f'create observation;type=Observation,name={q}_{i},object=State{i},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=1e-6,initial_time_step=1e-6,
                  max_timestep_increase_factor=1,minimum_timestep=1e-10,nr_tolerance=1e-12,
                  maximum_time_allowed=120,make_timeseries_uniform='No',record_results='No',
                  alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'material.ohq';model.write_text('\n'.join(lines)+'\n')
    raw=run_engine(folder,model)
    results=[]
    maximum={q:0. for q in quantities}
    tolerances={q:(1e-8 if q=='pressure_head' else 1e-10) for q in quantities}
    for i,ref in enumerate(expected):
        target={**ref,'Storage':ref['water_content']}
        native={q:raw[f'{q}_{i}'][-1][1] for q in quantities}
        if any(abs(raw[f'{q}_{i}'][-1][0]-24e-6)>1e-10 for q in quantities):
            raise ValueError('Incomplete material-point observation window.')
        errors={q:abs(native[q]-target[q]) for q in quantities}
        # Pressure inversion loses digits near saturation; tolerance is 10 nm head.
        for q in quantities:
            maximum[q]=max(maximum[q],errors[q])
            if errors[q]>tolerances[q]+1e-10*abs(target[q]):
                raise ValueError(f'Native A1 material mismatch at state {i}, {q}: {native[q]} vs {target[q]}')
        results.append(dict(input=states[i],reference=target,native=native,absolute_error=errors))
    return dict(passed=True,scope='Sealed scalar material law checks only; not full A1 hydrology or spatial/transient validation',
                native_ohq=True,states=results,maximum_absolute_error=maximum,
                template_sha256=sha256(TEMPLATE),binary_sha256=sha256(BINARY),
                absolute_tolerances=tolerances,relative_tolerance=1e-10,
                build=json.loads((BINARY.parent/'build.json').read_text()),
                material_adapter_sha256=sha256(__file__))

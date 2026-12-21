"""Generic nonlinear scaled-water rendering of the bounded source-forced case."""
import copy
import json
from pathlib import Path

from hydrology.a1_scaled_water import MU, REACTION_SCALE, components
from hydrology.a1_source_forced import render as physical_render
from validation.reference_history import write_json

RELATIVE_STEP = 1e-6


def render(folder, source, registration, variant, steps):
    folder = Path(folder)
    model, initial, duration, declared = physical_render(folder, source, registration, variant, steps)
    templates = components()
    generated = json.loads((folder/'element_soil_components.json').read_text())
    for name, block in list(generated.items()):
        if name.startswith('A1 Element Node '):
            soil = copy.deepcopy(templates['A1 Scaled Reference Soil'])
            soil.update({k:v for k,v in block.items() if k.startswith('tri_mean_')})
            generated[name] = soil
        elif name.startswith('A1 Element Edge '):
            block['flow'].update(expression='algebraic_flux/water_scale.s', unit='1/day')
            block['physical_flow'] = dict(type='expression', expression='flow*water_scale.s', unit='m^3/day')
    write_json(folder/'element_soil_components.json', generated)
    template_file = folder/'scaled_water_components.json'
    write_json(template_file, templates)
    lines = []
    for line in model.read_text().splitlines():
        if line.startswith('create block;type=A1 Element Node '):
            line += f',water_scale={MU:.17g}'
        elif line.startswith('create block;type=A1 Exchange Bath Diagnostic,'):
            line = line.replace('A1 Exchange Bath Diagnostic', 'A1 Scaled Ledger') + f',water_scale={MU:.17g},initial_physical_water=10'
        elif line.startswith('create block;type=A1 Nodal Reaction Controller,'):
            fields = dict(part.split('=', 1) for part in line.split(';', 1)[1].split(','))
            fields['type'] = 'A1 Scaled Reaction Controller'
            fields['cap_coordinate'] = format(float(fields.pop('water_cap'))/MU, '.17g')
            fields['water_scale'] = format(MU, '.17g')
            fields['flux_scale'] = format(REACTION_SCALE, '.17g')
            line = 'create block;' + ','.join(f'{k}={v}' for k,v in fields.items())
        elif line.startswith('create link;'):
            for before, after in [('A1 Prescribed Exchange Diagnostic','A1 Scaled Prescribed Exchange'), ('A1 Nodal Reaction Transfer','A1 Scaled Reaction Transfer'), ('A1 Nodal Reaction Closure','A1 Scaled Reaction Closure')]:
                line = line.replace('type='+before+',', 'type='+after+',')
        elif line.startswith('create observation;'):
            fields = dict(part.split('=',1) for part in line.split(';',1)[1].split(','))
            if fields['expression'] == 'Storage' and not fields['name'].startswith('coordinate_'):
                line = line.replace('expression=Storage,', 'expression=physical_water,')
            elif fields['expression'] == 'flow':
                line = line.replace('expression=flow,', 'expression=physical_flow,')
        if 'quantity=water_jacobian_relative_step,' not in line:
            lines.append(line)
    first = next(i for i,line in enumerate(lines) if line.startswith('create block;'))
    lines.insert(first, f'addtemplate;filename={template_file}')
    lines.append(f'setvalue;object=system,quantity=water_jacobian_relative_step,value={RELATIVE_STEP:.17g}')
    model.write_text('\n'.join(lines)+'\n')
    return model, initial, duration, declared

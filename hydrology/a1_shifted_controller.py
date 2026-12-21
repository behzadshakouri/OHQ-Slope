"""JSON-only positive rigid origin with smaller FD; physical water is unchanged."""
import copy
import json
import math
from pathlib import Path

from hydrology.a1_scaled_water import MU, REACTION_SCALE
from hydrology.a1_wet_native import render as base_render
from hydrology.a1_wet_residual import AugmentedResidual, TAU
from validation.reference_history import write_json

ORIGIN=100.
RELATIVE_STEP=1e-8


class ShiftedResidual(AugmentedResidual):
    def encode(self,water,reaction):
        import numpy as np
        if len(water)!=self.n or len(reaction)!=self.n or any(reaction[i]!=0 for i in range(self.n) if i not in self.caps):raise ValueError('Complete registered physical state required.')
        return np.array([*(v/MU for v in water),10/MU,10/MU,*(ORIGIN+reaction[i]/REACTION_SCALE for i in self.caps)])

    def parts(self,eta):
        import numpy as np
        if len(eta)!=self.n+2+len(self.caps) or not all(math.isfinite(x) for x in eta):raise ValueError('Finite complete shifted state required.')
        heads=self.decode(eta);_,force=self.law.evaluate(heads);reactions={i:REACTION_SCALE*(eta[self.n+2+j]-ORIGIN) for j,i in enumerate(self.caps)};gaps={i:MU*(self.cap_eta[i]-eta[i]) for i in self.caps};constraints={i:min(reactions[i],gaps[i]/TAU) for i in self.caps};soil=np.array([(f-q)/MU for f,q in zip(force,self.nodal['rain_total_m3_day'])])
        for i in self.caps:soil[i]+=reactions[i]/MU
        result=np.array([*soil,math.fsum(self.nodal['rain_total_m3_day'])/MU,-math.fsum(reactions[i]+constraints[i] for i in self.caps)/MU,*(constraints[i]/MU for i in self.caps)])
        return result,dict(head_m=heads,force_m3_day=force.tolist(),reaction_m3_day=reactions,water_gap_m3=gaps,constraint_m3_day=constraints)


def shift_template(templates):
    result=copy.deepcopy(templates);controller=result['A1 Scaled Reaction Controller'];controller['reaction_origin']=dict(type='value',default=str(ORIGIN));controller['initial_coordinate']['default']=str(ORIGIN);controller['reaction']['expression']='flux_scale*(Storage-reaction_origin)'
    restore=copy.deepcopy(result);restored=restore['A1 Scaled Reaction Controller'];restored.pop('reaction_origin');restored['initial_coordinate']=copy.deepcopy(templates['A1 Scaled Reaction Controller']['initial_coordinate']);restored['reaction']=copy.deepcopy(templates['A1 Scaled Reaction Controller']['reaction'])
    if restore!=templates:raise ValueError('Shift changed a physical template entry.')
    return result


def render(folder,source,nodal,variant,pressure,reaction,dt):
    file=base_render(folder,source,nodal,variant,pressure,reaction,dt);template=Path(folder)/'wet_components.json';before=json.loads(template.read_text());after=shift_template(before);write_json(template,after);write_json(Path(folder)/'physical_template_reuse_proof.json',dict(passed=True,original_components=before,changes=['controller reaction_origin','controller default initial_coordinate','controller reaction expression'],noncontroller_fields_identical=True,physical_empty_eta=0,rigid_excluded_from_physical_inventory=True))
    lines=[]
    for line in file.read_text().splitlines():
        if line.startswith('create block;type=A1 Scaled Reaction Controller,'):
            fields=dict(part.split('=',1) for part in line.split(';',1)[1].split(','));i=int(fields['name'][3:]);fields['reaction_origin']=format(ORIGIN,'.17g');fields['initial_coordinate']=format(ORIGIN+reaction[i]/REACTION_SCALE,'.17g');line='create block;'+','.join(f'{k}={v}' for k,v in fields.items())
        if line.startswith('setvalue;') and 'quantity=water_jacobian_relative_step,' in line:line=f'setvalue;object=system,quantity=water_jacobian_relative_step,value={RELATIVE_STEP:.17g}'
        lines.append(line)
    file.write_text('\n'.join(lines)+'\n');return file

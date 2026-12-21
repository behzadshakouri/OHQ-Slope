"""Two bounded generic source histories with retained independent reference caches."""
import argparse
import ast
import json
import math
from pathlib import Path
import re

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_nodal_registration import register
from hydrology.a1_scaled_source import render, RELATIVE_STEP
from hydrology.a1_scaled_water import REACTION_SCALE
from hydrology.a1_source_forced import ForcedReference, control, trial
from hydrology.column import ROOT, parse_raw
from scripts.a1_element_nonlinear import candidate
from validation.reference_history import sha256, write_json


def equation_identity(old):
    """The cache producer's equations and original renderer must be identical ASTs."""
    def definitions(path):
        return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(path.read_text()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    before, after = definitions(old), definitions(ROOT/'hydrology/a1_source_forced.py')
    return all(before[name] == after[name] for name in ('control','ForcedReference','edges','render'))


def retained(cache, nodal, variant, panels):
    import numpy as np
    initial, duration = control(nodal, variant)
    label = 'coarse' if panels == 2048 else 'fine'
    with np.load(cache, allow_pickle=False) as data:
        times = data[f'time_{label}_days']; water = data[f'water_{label}_m3']
    if water.shape != (panels+1,len(initial['storage_m3'])) or not np.all(np.isfinite(water)) or not np.array_equal(times,np.arange(panels+1)*(duration/panels)) or not np.array_equal(water[0],initial['storage_m3']):
        raise ValueError('Retained reference grid/initial-state identity failed.')
    ref = object.__new__(ForcedReference)
    ref.registration=nodal; ref.geometry=nodal['geometry']; ref.variant=variant
    ref.duration=duration; ref.panels=panels; ref.dt=duration/panels
    ref.material=nodal_material(variant); ref.initial=initial['storage_m3']; ref.water=water.tolist()
    ref.max_mass_error=max(abs(math.fsum(x)-math.fsum(ref.initial)-math.fsum(nodal['rain_total_m3_day'])*j*ref.dt) for j,x in enumerate(ref.water))
    if ref.max_mass_error>1e-10:raise ValueError('Retained physical reference mass failed.')
    return ref


def compare_history(folder, previous, declared):
    current=parse_raw(folder/'raw_observations.txt');old=parse_raw(previous/'raw_observations.txt')
    error={'pressure_m':0.,'water_m3':0.}
    for name, rows in current.items():
        if not (name.startswith('pressure_') or name.startswith('water_')):continue
        prior=old[name]
        if len(rows)!=len(prior) or any(abs(a[0]-b[0])>1e-12 for a,b in zip(rows,prior)):raise ValueError('Retained physical history time grid differs.')
        kind='pressure_m' if name.startswith('pressure_') else 'water_m3'
        for i,(a,b) in enumerate(zip(rows,prior)):
            av=declared[name] if i==0 else a[1];bv=declared[name] if i==0 else b[1]
            error[kind]=max(error[kind],abs(av-bv))
    return dict(passed=error['pressure_m']<=2e-8 and error['water_m3']<=1e-10,errors=error)


def study(source,build,registration,previous,baseline,output):
    source,build,registration,previous,baseline,output=[Path(p).resolve() for p in (source,build,registration,previous,baseline,output)]
    case=json.loads(registration.read_text());prior=json.loads((previous/'provenance.json').read_text())
    if not json.loads((previous/'summary.json').read_text())['passed'] or sha256(registration)!=prior['registration_sha256']:raise ValueError('Qualified identical registration required.')
    if not equation_identity(baseline):raise ValueError('Retained reference equations changed.')
    for file,digest in prior['profile_sha256'].items():
        actual=baseline if file==str(ROOT/'hydrology/a1_source_forced.py') else Path(file)
        if sha256(actual)!=digest:raise ValueError('Retained producer profile differs: '+file)
    inputs={str(Path(case['source'])/f):h for f,h in case['source_sha256'].items()}
    if any(sha256(f)!=h for f,h in inputs.items()):raise ValueError('Registered source changed.')
    derivative=previous.parent.parent/'40_A1_Generic_Element_Derivatives_2026-12-21/domain_resolved'
    gate=json.loads((derivative/'summary.json').read_text());dp=json.loads((derivative/'provenance.json').read_text())
    if not gate['passed'] or any(sha256(f)!=h for f,h in dp['profile_sha256'].items()):raise ValueError('Generic initial derivative prerequisite changed.')
    if sha256(registration)!=dp['registration_sha256']:raise ValueError('Derivative registration differs.')
    output.mkdir(exist_ok=False);binary,provenance=candidate(source,build,output)
    names=set(prior['profile_sha256'])|{str(ROOT/f) for f in ('hydrology/a1_scaled_source.py','hydrology/a1_scaled_water.py','scripts/a1_scaled_source.py')}
    hashes={f:sha256(f) for f in names}
    caches={str(previous/f'reference_{fit}.npz'):sha256(previous/f'reference_{fit}.npz') for fit in case['variants']}
    prior_outputs={str(previous/f'{fit}_200'/name):sha256(previous/f'{fit}_200'/name) for fit in case['variants'] for name in ('raw_observations.txt','summary.json','nodal_registration.json')}
    provenance.update(profile_sha256=hashes,registration_sha256=sha256(registration),retained_caches=caches,retained_outputs=prior_outputs,retained_producer_provenance_sha256=sha256(previous/'provenance.json'),equation_identity=True,baseline_sha256=sha256(baseline),source_inputs_sha256=inputs)
    write_json(output/'provenance.json',provenance);records=[];current='reference'
    try:
        for fit,variant in case['variants'].items():
            current=fit;nodal=register(case,8,4,fit);old=previous/f'{fit}_200'
            if nodal!=json.loads((old/'nodal_registration.json').read_text()) or not json.loads((old/'summary.json').read_text())['passed']:raise ValueError('Retained physical nodal registration differs.')
            cache=previous/f'reference_{fit}.npz';coarse=retained(cache,nodal,variant,2048);fine=retained(cache,nodal,variant,4096)
            if any(sha256(f)!=h for f,h in {**hashes,**caches,**prior_outputs,**inputs}.items()) or sha256(binary)!=provenance['binary_sha256']:raise ValueError('Inputs changed before native solve.')
            folder=output/f'{fit}_200';result=trial(folder,source,binary,nodal,variant,200,coarse,fine,renderer=render,reaction_scale=REACTION_SCALE)
            details=(folder/'solution_details.txt').read_text();step=re.search(r'water_jacobian_relative_step\s*:\s*(\S+)',details)
            result['criteria']['effective_FD']=bool(step) and math.isclose(float(step[1]),RELATIVE_STEP,rel_tol=1e-12)
            result['criteria']['finest_continuous']=result['errors']['continuous_pressure_m']<=5e-4
            declared=render_declared(nodal,variant)
            comparison=compare_history(folder,old,declared);result['physical_coordinate_comparison']=comparison
            result['criteria']['physical_coordinate_equivalence']=comparison['passed'];result['passed']=all(result['criteria'].values());result['fit']=fit
            write_json(folder/'summary.json',result);records.append(result);write_json(output/'partial.json',records);print(fit,result['passed'],flush=True)
            if not result['passed']:raise ValueError('Generic source-history gate failed; stop.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**caches,**prior_outputs,**inputs}.items()) and sha256(registration)==provenance['registration_sha256'] and sha256(binary)==provenance['binary_sha256'] and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and all(sha256(f)==h for f,h in provenance['object_sha256'].items())
        result=dict(passed=unchanged and len(records)==2 and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,generic_presaturation_histories_qualified=unchanged and len(records)==2 and all(r['passed'] for r in records),new_native_histories=2,new_reference_grid_integrations=0,ready_for_native_forward=False,source_boundary_switching_qualified=False,scope='Bounded generic pre-saturation dynamics/equivalence only; no newly established generic time order, saturation or physical validation')
        write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def render_declared(nodal,variant):
    initial,_=control(nodal,variant)
    return {**{f'pressure_{i}':v for i,v in enumerate(nodal['initial_head_m'])},**{f'water_{i}':v for i,v in enumerate(initial['storage_m3'])}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('source','build','registration','previous','baseline','output'):parser.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args();r=study(a.source,a.build,a.registration,a.previous,a.baseline,a.output)
    print('Generic source pre-saturation histories passed:',r['passed'])
    if not r['passed']:raise SystemExit('Generic source history gates failed; preserve artifacts.')


if __name__=='__main__':main()

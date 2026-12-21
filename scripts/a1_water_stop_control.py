"""Isolated water-only state-stop candidate: setter guard and two one-step controls."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess

from hydrology.a1_material import reference
from hydrology.a1_nodal_registration import register
from hydrology.a1_shifted_controller import ShiftedResidual
from hydrology.a1_scaled_water import MU
from hydrology.a1_source_forced import edges
from hydrology.a1_zero_cap import head_from_water,W_TOL
from hydrology.column import ROOT,parse_raw
from scripts.a1_water_jacobian import object_names
from validation.reference_history import sha256,write_json

BASE='d6dc823bdcbf4c5761b4541ac2992b3c8a522e1e'
JSONCPP='ca98c98457b1163cca1f7d8db62827c115fec6d1'


def compile_guard(build,output):
    text=(build/'Makefile').read_text();lines=text.splitlines();keys=('DEFINES','CXXFLAGS','INCPATH','LFLAGS','LIBS','LINK','CXX');f={k:next(s.split('=',1)[1].strip() for s in lines if s.startswith(k+' ')) for k in keys};objects=[build/name for name in object_names(text) if name!='main.o'];obj=output/'setting_guard.o';binary=output/'setting_guard';commands=[[f['CXX'],*shlex.split(f['CXXFLAGS'].replace('$(DEFINES)',f['DEFINES'])+' '+f['INCPATH']),'-c',str(ROOT/'scripts/native/a1_water_stop_setting.cpp'),'-o',str(obj)],[f['LINK'],*shlex.split(f['LFLAGS']),'-o',str(binary),str(obj),*map(str,objects),*shlex.split(f['LIBS'].replace('$(SUBLIBS)',''))]]
    with (output/'guard_build.log').open('w') as log:
        for command in commands:subprocess.run(command,cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    return binary,commands


def study(source,build,registration,trace_dir,review_dir,executed_source,manifest,output):
    import numpy as np
    source,build,registration,trace_dir,review_dir,executed_source,manifest,output=[Path(p).resolve() for p in (source,build,registration,trace_dir,review_dir,executed_source,manifest,output)];spec=json.loads(manifest.read_text());old=json.loads((trace_dir/'provenance.json').read_text());rp=json.loads((review_dir/'provenance.json').read_text());case=json.loads(registration.read_text());head=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip();runner=str(ROOT/'scripts/a1_wet_single_step_trace.py')
    if spec['base_commit']!=BASE or head!=spec['candidate_commit'] or subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD^'],text=True).strip()!=BASE or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():raise ValueError('Clean exact isolated child candidate required.')
    changed=set(subprocess.check_output(['git','-C',str(source),'diff','--name-only',BASE,head],text=True).splitlines())
    if changed!={'aquifolium/include/System.h','aquifolium/src/System.cpp','resources/settings.json'} or subprocess.check_output(['git','-C',str(source/'jsoncpp'),'rev-parse','HEAD'],text=True).strip()!=JSONCPP:raise ValueError('Candidate source/jsoncpp scope differs.')
    if not json.loads((review_dir/'summary.json').read_text())['passed'] or any(sha256(f)!=h for f,h in rp['retained_sha256'].items()) or sha256(executed_source)!=old['profile_sha256'][runner]:raise ValueError('Exact prior actual trace/root review required.')
    for f,h in old['profile_sha256'].items():
        if sha256(executed_source if f==runner else f)!=h:raise ValueError('Original executed physical profile changed.')
    if any(sha256(f)!=h for f,h in {**old['retained_sha256'],**old['object_sha256']}.items()) or any(sha256(Path(old['source'])/f)!=h for f,h in old['tracked_source_sha256'].items()) or sha256(old['binary'])!=old['binary_sha256'] or sha256(registration)!=old['registration_sha256']:raise ValueError('Original candidate/inputs changed.')
    output.mkdir(exist_ok=False)
    with (output/'make_check.log').open('w') as log:subprocess.run(['make','-q'],cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    original=build/'OpenHydroQual-Console';binary=output/f'stop_console_{sha256(original)[:12]}';shutil.copy2(original,binary);binary.chmod(binary.stat().st_mode & ~0o222);tracked=subprocess.check_output(['git','-C',str(source),'ls-files','-z'],text=True).split('\0');sources={f:sha256(source/f) for f in tracked if f and (source/f).is_file()};objects={str(build/name):sha256(build/name) for name in object_names((build/'Makefile').read_text())};hashes={str(ROOT/f):sha256(ROOT/f) for f in ('scripts/a1_water_stop_control.py','scripts/native/a1_water_stop_setting.cpp','hydrology/a1_shifted_controller.py','hydrology/a1_wet_residual.py','hydrology/a1_nonlinear_cap_reference.py','hydrology/a1_material.py','hydrology/a1_zero_cap.py','hydrology/a1_nodal_registration.py','hydrology/a1_elements.py','scripts/a1_wet_native_probe.py','patches/openhydroqual/0004-water-state-update-tolerance.patch')};retained={str(trace_dir/name):sha256(trace_dir/name) for name in ('provenance.json','wet.ohq','wet_components.json','declared_initial.json','raw_observations.txt','native.log','accepted_eta_sv0.txt','replay_scope.json','state_residual_review.json','independent_root.json')};retained.update({str(review_dir/name):sha256(review_dir/name) for name in ('summary.json','provenance.json')});retained[str(manifest)]=sha256(manifest);provenance=dict(source=str(source),source_head=head,base_commit=BASE,jsoncpp_commit=JSONCPP,changed_files=sorted(changed),tracked_source_sha256=sources,object_sha256=objects,profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),binary=str(binary),binary_sha256=sha256(binary),original_candidate_provenance=str(trace_dir/'provenance.json'),planned_native_steps=2);write_json(output/'provenance.json',provenance);records=[];current='guard'
    try:
        seed=json.loads((trace_dir/'state_residual_review.json').read_text());initial=np.array(seed['initial_eta']);root=json.loads((trace_dir/'independent_root.json').read_text());dt=json.loads((trace_dir/'replay_scope.json').read_text())['dt_day'];v=case['variants']['full'];nodal=register(case,8,4,'full');model=ShiftedResidual(nodal,v);old_model=(trace_dir/'wet.ohq').read_text();templates=trace_dir/'wet_components.json';folders={}
        for label,tolerance in [('default',None),('tight',1e-15)]:
            folder=output/label;folder.mkdir();shutil.copy2(templates,folder/'wet_components.json');text=old_model.replace(str(trace_dir),str(folder)).replace(str(Path(old['source'])),str(source));extra='' if tolerance is None else f'setvalue;object=system,quantity=water_nr_state_tolerance,value={tolerance:.17g}\n';file=folder/'wet.ohq';file.write_text(text+extra)
            if text.replace(str(folder),str(trace_dir)).replace(str(source),str(Path(old['source'])))!=old_model or sha256(folder/'wet_components.json')!=sha256(templates):raise ValueError('Physical one-step model changed.')
            write_json(folder/'physical_input_proof.json',dict(passed=True,only_new_explicit_quantity=None if tolerance is None else 'water_nr_state_tolerance=1e-15',physical_components_identical=True));folders[label]=(folder,file)
        guard,commands=compile_guard(build,output)
        with (output/'setting_guard.log').open('w') as log:process=subprocess.run([str(guard),str(source/'resources')+'/',str(folders['default'][0])+'/',str(folders['default'][1])],cwd=output,stdout=log,stderr=subprocess.STDOUT,timeout=60)
        if process.returncode:raise ValueError('Native setter/reload guard failed; stop before controls.')
        guard_result=json.loads(next(line[7:] for line in (output/'setting_guard.log').read_text().splitlines() if line.startswith('RESULT ')));write_json(output/'setting_guard_summary.json',dict(**guard_result,build_commands=commands,binary_sha256=sha256(guard)))
        if not guard_result['passed']:raise ValueError('Setter guard did not pass.')
        old_eta=np.loadtxt(trace_dir/'accepted_eta_sv0.txt',comments='#')[:,1];old_raw=parse_raw(trace_dir/'raw_observations.txt')
        for label,tolerance in [('default',1e-10),('tight',1e-15)]:
            current=label;folder,file=folders[label]
            if any(sha256(f)!=h for f,h in {**hashes,**retained,**objects}.items()) or sha256(binary)!=provenance['binary_sha256']:raise ValueError('Candidate/input changed before one-step run.')
            with (folder/'native.log').open('w') as log:process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt'),'OHQ_NRLOG':'1','OHQ_NRVEC':'1','OHQ_XDUMP':str(folder/'accepted_eta')},timeout=125)
            if process.returncode:raise ValueError('New candidate one-step execution failed.')
            raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,val in raw['water_0']]
            if len(times)!=2 or abs(times[-1]-dt)>1e-15 or any([t/24 for t,val in rows]!=times for rows in raw.values()) or any(not math.isfinite(val) for rows in raw.values() for t,val in rows):raise ValueError('Exactly one complete finite step required.')
            eta=np.loadtxt(folder/'accepted_eta_sv0.txt',comments='#')[:,1];R,_=model.parts(eta);R[:42]+=(eta[:42]-initial[:42])/dt;physical_R=float(max(abs(R[:40])))*MU;water=np.array([raw[f'water_{i}'][-1][1] for i in range(40)]);heads=[raw[f'pressure_{i}'][-1][1] for i in range(40)];totalheads=[raw[f'head_{i}'][-1][1] for i in range(40)];K=[raw[f'K_{i}'][-1][1] for i in range(40)];vol=np.array(nodal['geometry']['lumped_volume_m3']);reference_water=np.array(root['water_m3']);water_error=float(max(abs(water-reference_water)/vol));flow=0.;constitutive=0.;constitutiveK=0.;bands=True;phi=negative=cap=0.
            for i,h in enumerate(heads):
                expected=reference(h,model.law.material);constitutive=max(constitutive,abs(water[i]/vol[i]-expected['water_content']));constitutiveK=max(constitutiveK,abs(K[i]-expected['conductivity_y']));w=reference_water[i]/vol[i];lo=head_from_water(w-W_TOL,model.law.material);hi=head_from_water(w+W_TOL,model.law.material);bands=bands and lo<=h<=hi
            for e,l,a,b,shape,ids in edges(nodal,v):
                expected=shape*math.fsum(K[i] for i in ids)/3*(totalheads[a]-totalheads[b]);actual=raw[f'flow_{e}_{l}'][-1][1];flow=max(flow,abs(actual-expected),abs(actual-raw[f'unlimited_{e}_{l}'][-1][1]))
            for i in model.caps:phi=max(phi,abs(raw[f'constraint_{i}'][-1][1]));negative=max(negative,-raw[f'reaction_{i}'][-1][1]);cap=max(cap,water[i]-model.cap_eta[i]*MU)
            physical_total=math.fsum(water)+raw['Rain_water'][-1][1]+raw['Collector_water'][-1][1];initial_total=math.fsum(initial[:42])*MU;mass=abs(physical_total-initial_total);details=(folder/'solution_details.txt').read_text();setting=re.search(r'water_nr_state_tolerance\s*:\s*(\S+)',details);effective=float(setting[1]) if setting else None;log=(folder/'native.log').read_text();iterations=sum(line.startswith('NRLOG ') for line in log.splitlines());criteria=dict(effective_setting=effective==tolerance,physical_input=json.loads((folder/'physical_input_proof.json').read_text())['passed'],finite=bool(np.all(np.isfinite(eta))))
            if label=='default':
                eta_error=float(max(abs(eta-old_eta)));endpoint_error=max(abs(raw[f'water_{i}'][-1][1]-old_raw[f'water_{i}'][-1][1])/vol[i] for i in range(40));criteria.update(default_eta=eta_error<=1e-12,default_water=endpoint_error<=1e-11,default_iterations=iterations==5,old_inaccuracy_retained=physical_R>1e-8)
            else:
                eta_error=None;endpoint_error=None;criteria.update(physical_BE=physical_R<=1e-8,reference_water=water_error<=1e-11,head_bands=bool(bands),global_mass=mass<=1e-10,flow_law=flow<=1e-8,forward_water=constitutive<=1e-11,forward_K=constitutiveK<=1e-10,constraint=phi<=1e-10,negative_reaction=negative<=1e-10,cap=cap<=1e-10)
            criteria={key:bool(value) for key,value in criteria.items()};r=dict(label=label,passed=all(criteria.values()),criteria=criteria,effective_water_nr_state_tolerance=effective,Newton_iterations=iterations,physical_BE_defect_m3_day=physical_R,volumetric_water_error_to_local_root=water_error,default_eta_difference=eta_error,default_endpoint_water_difference=endpoint_error,physical_global_mass_m3=mass,flow_law_m3_day=flow,forward_water_content=constitutive,forward_K_m_day=constitutiveK,constraint_m3_day=phi,negative_reaction_m3_day=negative,cap_excess_m3=cap,scope='One-step stopping control, not a full history/physical validation');records.append(r);write_json(folder/'summary.json',r);write_json(output/'partial.json',records);print(label,r['passed'],flush=True)
            if not r['passed']:raise ValueError('One-step default/tight candidate control failed; stop.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**objects,**old['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in sources.items()) and all(sha256(Path(old['source'])/f)==h for f,h in old['tracked_source_sha256'].items()) and sha256(old['binary'])==old['binary_sha256'] and sha256(binary)==provenance['binary_sha256'];result=dict(passed=unchanged and len(records)==2 and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,setting_guard=guard_result,new_candidate_commit=head,original_candidate_commit=BASE,native_hydrologic_steps=2,new_reference_roots=0,new_full_histories=0,one_step_control_qualified=unchanged and len(records)==2 and all(r['passed'] for r in records),full_history_qualified=False,physical_validation=False,scope='Isolated water-only stopping setter/default/tight one-step controls');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','build','registration','trace-dir','review-dir','executed-source','manifest','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.trace_dir,a.review_dir,a.executed_source,a.manifest,a.output);print('Water stop candidate one-step controls passed:',r['passed'])
    if not r['passed']:raise SystemExit('Water stop candidate controls failed; preserve artifacts.')


if __name__=='__main__':main()

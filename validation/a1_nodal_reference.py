"""Guarded original source boundary prefix and sensor loop, never transient solve."""
import argparse
import ast
import copy
import importlib.util
import json
from pathlib import Path

from hydrology.a1_nodal_registration import GRIDS
from hydrology.a1_registration import AUDITED_SOLVER_SHA256
from validation.reference_history import sha256,write_json


def run(source,output):
    import numpy as np
    import scipy
    source,output=Path(source).resolve(),Path(output).resolve();file=source/'richards2d.py'
    if sha256(file)!=AUDITED_SOLVER_SHA256:raise ValueError('Unaudited source solver.')
    spec=importlib.util.spec_from_file_location('source_a1_nodal',file);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    tree=ast.parse(file.read_text());original=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='solve');function=copy.deepcopy(original);body=[]
    for statement in function.body:
        body.append(statement)
        if isinstance(statement,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='q_rain' for t in statement.targets):break
    else:raise ValueError('Source boundary prefix not found.')
    if any(isinstance(n,ast.While) for b in body for n in ast.walk(b)):raise ValueError('Transient loop must not enter reference prefix.')
    names=('x','s','idx','X','Y','q_rain','seep','crest','thr','h')
    function.name='boundary_prefix';function.body=body+[ast.Return(ast.Dict(keys=[ast.Constant(v) for v in names],values=[ast.Name(id=v,ctx=ast.Load()) for v in names]))]
    sensor=ast.parse('def sensor_readout(x,s,idx,H_):\n pass').body[0]
    out_assignment=next(n for n in original.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='out' for t in n.targets))
    sensor_loop=next(n for n in original.body if isinstance(n,ast.For) and isinstance(n.target,ast.Tuple) and any(isinstance(t,ast.Name) and t.id=='k' for t in n.target.elts))
    sensor.body=[copy.deepcopy(out_assignment),copy.deepcopy(sensor_loop),ast.Return(ast.Name(id='out',ctx=ast.Load()))]
    code=ast.Module(body=[function,sensor],type_ignores=[]);ast.fix_missing_locations(code);exec(compile(code,str(file),'exec'),module.__dict__)
    params=json.loads((source/'params_A1.json').read_text());output.mkdir(parents=True,exist_ok=False);records=[]
    for nx,nz in GRIDS:
        for fit,p in params.items():
            d=module.boundary_prefix(.03,p['Ks'],por=p['por'],psi0=p['psi0'],Ka=p['Ka'],layers=p['layers'],hp=p['hp'],nx=nx,nz=nz)
            # Independent original interpolation on constant, x, z and a non-affine nodal history.
            fields=np.array([np.ones(len(d['X'])),d['X'],d['Y'],np.sin(np.arange(len(d['X']))*.73)+d['X']*.1+d['Y']**2])
            observations=module.sensor_readout(d['x'],d['s'],d['idx'],fields)
            record=dict(fit=fit,nx=nx,nz=nz,nodes_m=np.c_[d['X'],d['Y']].tolist(),rain_total_m3_day=(24*d['q_rain']).tolist(),seepage_nodes=d['seep'].tolist(),crest_nodes=d['crest'].tolist(),threshold_heads_m=d['thr'].tolist(),initial_head_m=d['h'].tolist(),synthetic_heads_m=fields.tolist(),source_sensor_kPa={k:v.tolist() for k,v in observations.items()})
            write_json(output/f'{fit}_x{nx}_z{nz}.json',record);records.append(dict(fit=fit,nx=nx,nz=nz,nodes=len(d['X'])))
    assert sha256(file)==AUDITED_SOLVER_SHA256
    write_json(output/'summary.json',dict(source_solver_sha256=AUDITED_SOLVER_SHA256,source_unchanged=True,records=records,numpy=np.__version__,scipy=scipy.__version__,source_transient_solve_called=False,scope='Original boundary prefix and sensor loop on synthetic heads only'))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.source,a.output)


if __name__=='__main__':main()

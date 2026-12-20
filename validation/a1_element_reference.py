"""Isolated guarded original-A1 geometry AST/NumPy reference; never calls solve."""
import argparse
import ast
import copy
import importlib.util
import json
from pathlib import Path

from hydrology.a1_registration import AUDITED_SOLVER_SHA256
from validation.reference_history import sha256,write_json

GRIDS=((8,4),(16,8),(24,10))


def run(source,output):
    import numpy as np
    import scipy
    source,output=Path(source).resolve(),Path(output).resolve();file=source/'richards2d.py'
    if sha256(file)!=AUDITED_SOLVER_SHA256:raise ValueError('Unaudited source geometry version.')
    spec=importlib.util.spec_from_file_location('source_a1_mesh',file);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    tree=ast.parse(file.read_text());function=copy.deepcopy(next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='solve'))
    body=[]
    for statement in function.body:
        body.append(statement)
        if isinstance(statement,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='M' for t in statement.targets):break
    else:raise ValueError('Source geometry/lumped-mass prefix not found.')
    names=('X','Y','tri','A','Gx','Gy','M','b','c')
    function.name='geometry_prefix';function.body=body+[ast.Return(ast.Dict(keys=[ast.Constant(v) for v in names],values=[ast.Name(id=v,ctx=ast.Load()) for v in names]))]
    code=ast.Module(body=[function],type_ignores=[]);ast.fix_missing_locations(code);exec(compile(code,str(file),'exec'),module.__dict__)
    parameters=json.loads((source/'params_A1.json').read_text());records=[]
    output.mkdir(parents=True,exist_ok=False)
    for nx,nz in GRIDS:
        d=module.geometry_prefix(.03,.01,nx=nx,nz=nz);tri=d['tri'];nodes=np.c_[d['X'],d['Y']];centroids=nodes[tri].mean(axis=1);n=len(nodes)
        record=dict(nx=nx,nz=nz,nodes_m=nodes.tolist(),triangles=tri.tolist(),element_area_m2=d['A'].tolist(),lumped_volume_m3=d['M'].tolist(),gradient_x=d['b'].tolist(),gradient_z=d['c'].tolist(),variants={})
        rows=np.repeat(tri,3,1).ravel();cols=np.tile(tri,(1,3)).ravel()
        for fit,p in parameters.items():
            multipliers=np.ones(len(tri))
            for (a,b),m in zip(((-1,2.5),(2.5,3.9),(3.9,5.0)),p['layers']):multipliers[(centroids[:,1]>=a)&(centroids[:,1]<b)]*=m
            ke=24*p['Ks']*multipliers
            values=(ke[:,None,None]*(p['Ka']*d['Gx']+d['Gy'])).ravel();matrix=np.zeros((n,n));np.add.at(matrix,(rows,cols),values)
            record['variants'][fit]=dict(stiffness_m2_day=matrix.tolist())
        write_json(output/f'x{nx}_z{nz}.json',record);records.append(dict(nx=nx,nz=nz,nodes=n,elements=len(tri)))
    if sha256(file)!=AUDITED_SOLVER_SHA256:raise ValueError('Source changed during geometry reference.')
    write_json(output/'summary.json',dict(source_solver_sha256=AUDITED_SOLVER_SHA256,source_unchanged=True,records=records,numpy=np.__version__,scipy=scipy.__version__,source_solve_called=False,
                                        scope='Original guarded mesh/geometry prefix only; no transient/calibration/observations'))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.source,a.output)


if __name__=='__main__':main()

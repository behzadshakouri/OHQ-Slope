"""Read-only accepted-grid and Newton-cost audit; no solver/reference runs."""
import argparse
import json
from pathlib import Path
import re

from hydrology.column import parse_raw
from validation.reference_history import sha256,write_json


def audit(native_dir,expected_steps,output):
    native_dir,output=Path(native_dir).resolve(),Path(output).resolve();raw=parse_raw(native_dir/'raw_observations.txt');times=[t/24 for t,value in raw['water_0']];target=times[-1]/expected_steps;dts=[b-a for a,b in zip(times,times[1:])];groups=[]
    for line in (native_dir/'native.log').read_text().splitlines():
        if not line.startswith('NRLOG '):continue
        row=dict(re.findall(r'(\w+)=([^ ]+)',line))
        if row['it']=='1':groups.append([])
        if not groups:raise ValueError('Newton trace group missing first iteration.')
        groups[-1].append(row)
    if len(groups)!=len(dts):raise ValueError('Accepted-grid/Newton-group counts differ; cannot infer one accepted solve per group.')
    unusual=[dict(step=i+1,start_day=times[i],end_day=times[i+1],dt_day=dt,ratio_to_target=dt/target) for i,dt in enumerate(dts) if abs(dt-target)>1e-12];high=[dict(step=i+1,iterations=len(g),logged_start_day=float(g[0]['t']),accepted_end_day=times[i+1],next_dt_ratio=None if i+1==len(dts) else dts[i+1]/dts[i],last_NRLOG=g[-1]) for i,g in enumerate(groups) if len(g)>40];details=(native_dir/'solution_details.txt').read_text();r=dict(expected_steps=expected_steps,accepted_steps=len(dts),expected_dt_day=target,nonuniform_steps=unusual,max_Newton_iterations=max(len(g) for g in groups),high_cost_steps_over40=high,accepted_solve_groups=len(groups),cost_reduction_ratio_consistent=all(h['next_dt_ratio'] is not None and abs(h['next_dt_ratio']-.75)<1e-8 for h in high),expected_uniform_grid_passed=len(dts)==expected_steps and not unusual,solver_completed='completed                          : yes' in details,reported_retry_reductions_zero='time step reductions               : 0' in details,reported_retry_increases_zero='time step increases                : 0' in details,retained_sha256={str(native_dir/name):sha256(native_dir/name) for name in ('raw_observations.txt','native.log','solution_details.txt')},script_sha256=sha256(Path(__file__)),scope='Raw accepted cadence and actual Newton-cost trace; numerical accuracy against uniform reference is not assessed')
    write_json(output,r);return r


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--native-dir',type=Path,required=True);p.add_argument('--expected-steps',type=int,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(audit(a.native_dir,a.expected_steps,a.output),indent=2))


if __name__=='__main__':main()

"""General finite-radius audit for retained or new static wet-state probe outputs."""
import json
import math
from pathlib import Path

from hydrology.a1_scaled_water import MU
from scripts.a1_water_jacobian import read_matrix
from scripts.a1_wet_native_probe import throughput
from validation.reference_history import write_json


def audit(folder,output,model,variant,planned,pressure,dt,point_head_limit=None,relative_step=1e-6):
    import numpy as np
    folder,output=Path(folder),Path(output);output.mkdir(exist_ok=False)
    data=np.loadtxt(folder/'state.txt',skiprows=1);matrix,native_dt=read_matrix(folder/'matrix.txt')
    if data.shape!=(54,8) or not np.all(np.isfinite(data)) or native_dt!=dt:raise ValueError('Native state/dt shape mismatch.')
    eta,past,baseline,native_q,limited,rigid,head,radius=data.T;expected_q=throughput(model,variant,eta);expected_radius=relative_step*np.maximum(1e-12,np.maximum(np.maximum(abs(eta),abs(past)),abs(dt)*expected_q));ref,parts=model.parts(eta);ref[:42]+=(eta[:42]-past[:42])/dt
    bands=model.bands(eta,pressure);z=np.array([z for x,z in model.nodal['geometry']['nodes_m']]);native_pressure=head[:40]-z
    for i,row in enumerate(bands):row.update(native_pressure_m=float(native_pressure[i]),native_point_error_m=float(abs(native_pressure[i]-pressure[i])),native_in_band=bool(row['lower_head_m']<=native_pressure[i]<=row['upper_head_m']))
    residual_error=float(max(abs(ref-baseline)))*MU;expected=np.zeros((54,54));lines=(folder/'samples.txt').read_text().splitlines()
    if int(lines[0])!=54 or len(lines)!=1+54*3:raise ValueError('Incomplete native FD samples.')
    for col in range(54):
        d,xp,xm=map(float,lines[1+3*col].split());plus=eta.copy();minus=eta.copy();plus[col]=xp;minus[col]=xm
        if d!=radius[col] or xp!=eta[col]+d or xm!=eta[col]-d:raise ValueError('Native FD radius/sample mismatch.')
        fp,_=model.parts(plus);fm,_=model.parts(minus);fp[:42]+=(plus[:42]-past[:42])/dt;fm[:42]+=(minus[:42]-past[:42])/dt
        native_fp=np.array(list(map(float,lines[2+3*col].split())));native_fm=np.array(list(map(float,lines[3+3*col].split())))
        if native_fp.shape!=(54,) or native_fm.shape!=(54,) or not np.all(np.isfinite(native_fp)) or not np.all(np.isfinite(native_fm)):raise ValueError('Incomplete/nonfinite native FD residuals.')
        residual_error=max(residual_error,float(max(abs(fp-native_fp)))*MU,float(max(abs(fm-native_fm)))*MU);expected[:,col]=(fp-fm)/(xp-xm)
    np.savetxt(output/'expected_matrix.txt',expected,fmt='%.17g');spatial=matrix.copy();independent=expected.copy()
    for i in range(42):spatial[i,i]-=1/dt;independent[i,i]-=1/dt
    mask=np.ones((54,54),dtype=bool);mask[:40,:40]=False;scale=float(np.max(abs(expected)));soil_scale=float(np.max(abs(independent[:40,:40])));boundary_expected=model.boundary(eta)
    errors=dict(initial_eta=float(max(abs(eta-planned))),initial_past=float(max(abs(eta-past))),throughput_m3_day=float(max(abs(expected_q-native_q)))*MU,radius_relative=float(max(abs(radius-expected_radius)/expected_radius)),residual_physical_m3_day=residual_error,matrix_relative=float(np.max(abs(matrix-expected)))/scale,soil_spatial_relative=float(np.max(abs(spatial[:40,:40]-independent[:40,:40])))/soil_scale,boundary_absolute=float(np.max(abs((spatial-boundary_expected)[mask]))))
    restore=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')));limits=dict(initial_eta=1e-12,initial_past=1e-12,throughput_m3_day=1e-8,radius_relative=1e-12,residual_physical_m3_day=1e-8,matrix_relative=2e-7,soil_spatial_relative=2e-6,boundary_absolute=1e-5);criteria={k:errors[k]<=v for k,v in limits.items()}
    point_error=float(max(abs(native_pressure-np.array(pressure))))
    if point_head_limit is not None:errors['initial_head_m']=point_error;limits['initial_head_m']=point_head_limit;criteria['initial_head_m']=point_error<=point_head_limit
    criteria.update(native_head_bands=all(row['native_in_band'] for row in bands),rigid_and_nonlimited=bool(np.count_nonzero(rigid)==12 and np.all(rigid[:42]==0) and np.all(rigid[42:]==1) and np.all(limited==0)),restore=restore['restore_residual']<=1e-14 and restore['restore_state']<=1e-14)
    write_json(output/'initial_state_review.json',dict(head_bands=bands,native_pressure_m=native_pressure.tolist(),independent_throughput_normalized_day=expected_q.tolist(),native_throughput_normalized_day=native_q.tolist(),expected_radius=expected_radius.tolist(),native_radius=radius.tolist(),baseline_reference_residual=ref.tolist(),baseline_parts=parts))
    result=dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,restore=restore,raw_point_head_error_m=point_error,max_head_band_width_m=max(row['band_width_m'] for row in bands),baseline_node0_reaction_m3_day=parts['reaction_m3_day'][0],baseline_node0_gap_m3=parts['water_gap_m3'][0],native_node0_constraint_m3_day=float(baseline[model.n+2+model.caps.index(0)])*MU,baseline_node0_constraint_m3_day=parts['constraint_m3_day'][0],node0_matrix_column_max=float(max(abs(spatial[:,0]))),static_dt_day=dt,relative_step=relative_step,scope='Static native finite-radius residual/matrix audit, not a classical zero-head derivative or history')
    write_json(output/'summary.json',result);return result

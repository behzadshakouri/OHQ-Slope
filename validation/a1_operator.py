"""Offline saturated A1 operator audit; never a production hydrology solver."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_tensor_frozen import prepare, FIELDS
from validation.reference_history import sha256, write_json


def assemble(mesh, variant):
    """Assemble face Q=B H and dH/dt=A H with C=physical volume*Ss.

    Solve each weighted LS star independently in resistance coordinates. The
    stencil and tensor geometry are shared with the reviewed native renderer;
    the matrix is assembled here without invoking OHQ expressions.
    """
    basis = prepare(mesh, variant)
    n = len(mesh['cells'])
    neighbours = [set() for _ in range(n)]
    for face in basis['faces']:
        a, b = face['cells']
        neighbours[a].add(b); neighbours[b].add(a)
    gradients = []
    for i, star in enumerate(neighbours):
        xx = xr = rr = 0.
        rhs_x = [0.]*n; rhs_r = [0.]*n
        x, r = basis['coordinates'][i]
        for j in sorted(star):
            dx = basis['coordinates'][j][0]-x
            dr = basis['coordinates'][j][1]-r
            d2 = dx*dx+dr*dr
            xx += dx*dx/d2; xr += dx*dr/d2; rr += dr*dr/d2
            rhs_x[j] += dx/d2; rhs_x[i] -= dx/d2
            rhs_r[j] += dr/d2; rhs_r[i] -= dr/d2
        det = xx*rr-xr*xr
        if det <= 1e-12*(xx+rr)**2:
            raise ValueError('Rank-deficient layer-coordinate stencil.')
        m = basis['multipliers'][mesh['cells'][i]['material_region_id']]
        gradients.append(([(rr*u-xr*v)/det for u,v in zip(rhs_x,rhs_r)],
                          [(xx*v-xr*u)/(det*m) for u,v in zip(rhs_x,rhs_r)]))
    capacities = []
    for cell in mesh['cells']:
        ss = variant['regions'][cell['material_region_id']]['native_material']['specific_storage']
        value = cell['area_m2']*ss  # unit out-of-plane width = 1 m
        if not math.isfinite(value) or value <= 0:
            raise ValueError('Positive finite saturated physical capacity required.')
        capacities.append(value)
    operator = [[0.]*n for _ in range(n)]; fluxes = []
    for face in basis['faces']:
        a,b = face['cells']; direction = basis['aniso'] if face['direction_x'] else 1.
        ka = basis['base']*direction*basis['multipliers'][mesh['cells'][a]['material_region_id']]
        kb = basis['base']*direction*basis['multipliers'][mesh['cells'][b]['material_region_id']]
        g = face['face_area']/(face['distance_s']/ka+face['distance_e']/kb)
        row = [g*(face['tangent_x']*(gradients[a][0][j]+gradients[b][0][j])+
                  face['tangent_z']*(gradients[a][1][j]+gradients[b][1][j]))/2 for j in range(n)]
        row[a] += g; row[b] -= g; fluxes.append(row)
        for j,q in enumerate(row):
            operator[a][j] -= q/capacities[a]
            operator[b][j] += q/capacities[b]
    return dict(operator_per_day=operator,face_flux_coefficients_m2_day=fluxes,
                capacity_m2=capacities,basis=basis,neighbours=[sorted(s) for s in neighbours])


def audit(mesh, variant):
    """Separate algebra, spectral stability and a constructive extremum witness."""
    # Optional research dependency, confined to this offline audit.
    import numpy as np
    assembled = assemble(mesh, variant)
    a = np.array(assembled['operator_per_day']); c = np.array(assembled['capacity_m2'])
    scale = float(np.max(np.sum(np.abs(a), axis=1)))
    if not scale or not np.isfinite(a).all():
        raise ValueError('Non-finite or null operator.')
    constant = max(abs(math.fsum(row)) for row in a)/scale
    weighted = c[:,None]*a
    conservation = max(abs(math.fsum(weighted[:,j])) for j in range(len(c)))/float(np.max(np.sum(np.abs(weighted),axis=0)))
    field_error = 0.
    basis = assembled['basis']
    for ax,br,offset in FIELDS.values():
        heads = [ax*x+br*r+offset for x,r in basis['coordinates']]
        for face,row in zip(basis['faces'],assembled['face_flux_coefficients_m2_day']):
            m = basis['multipliers'][mesh['cells'][face['cells'][0]]['material_region_id']]
            nx,nz = face['normal']
            target = -face['face_area']*basis['base']*(basis['aniso']*m*ax*nx+br*nz)
            field_error = max(field_error,abs(math.fsum(q*h for q,h in zip(row,heads))-target))
    eigenvalues, eigenvectors = np.linalg.eig(a)
    dominant_index = int(np.argmax(eigenvalues.real))
    mode = eigenvectors[:,dominant_index]
    mode = mode/np.max(np.abs(mode))
    eigen_residual = float(np.max(np.abs(a@mode-eigenvalues[dominant_index]*mode)))/scale
    eigenmax = float(max(z.real for z in eigenvalues))
    threshold = 1e-12*scale
    negative = [(float(a[i,j]),i,j) for i in range(len(c)) for j in range(len(c)) if i!=j and a[i,j] < -threshold]
    nonlocal_terms = [(i,j,float(a[i,j])) for i in range(len(c)) for j in range(len(c))
                      if j!=i and j not in assembled['neighbours'][i] and abs(a[i,j])>threshold]
    witness = None
    if negative:
        value,i,j = min(negative)
        witness = dict(receiver_cell=i,donor_cell=j,baseline_head_m=10.,donor_perturbation_m=.001,
                       initial_receiver_derivative_m_day=.001*value,
                       explanation='At an initial global minimum H_i=10 m, a positive donor pulse causes dH_i/dt<0; no time integration is required to refute monotonicity.')
    criteria = dict(constant_identity=constant<=1e-12,capacity_weighted_conservation=conservation<=1e-12,
                    exact_field_flux=field_error<=1e-8,nonpositive_spectrum=eigenmax<=1e-10*scale,
                    monotone_off_diagonals=not negative,eigensolve_residual=eigen_residual<=1e-12)
    return dict(scope='Independent saturated closed-domain semidiscrete A1 audit; not native transient or physical validation',
                implementation_identities_passed=all(criteria[k] for k in ('constant_identity','capacity_weighted_conservation','exact_field_flux')),
                promotion_gate_passed=all(criteria.values()),criteria=criteria,
                relative_constant_residual=constant,relative_capacity_weighted_conservation=conservation,
                max_exact_field_flux_error_m3_day=field_error,operator_infinity_norm_per_day=scale,
                largest_eigenvalue_real_per_day=eigenmax,dominant_eigenpair_relative_residual=eigen_residual,
                dominant_mode=[[float(z.real),float(z.imag)] for z in mode],eigenvalues_per_day=[[float(z.real),float(z.imag)] for z in eigenvalues],
                negative_off_diagonals=len(negative),outside_one_hop_entries=len(nonlocal_terms),
                max_outside_one_hop_coefficient_per_day=max((abs(v) for _,_,v in nonlocal_terms),default=0.),
                extremum_witness=witness,**{k:v for k,v in assembled.items() if k!='basis'})


def study(registration, derivative, output):
    registration,derivative,output=map(lambda p:Path(p).resolve(),(registration,derivative,output))
    hashes=dict(registration=sha256(registration),derivative=sha256(derivative))
    case=json.loads(registration.read_text());prepared=json.loads(derivative.read_text())
    if (case.get('schema')!='ohq-slope.a1-registration.v1' or prepared.get('schema')!='ohq-slope.a1-mesh-derivative.v1'
            or prepared['source_registration_sha256']!=hashes['registration'] or not prepared['passed']):
        raise ValueError('Require matching canonical and conservative registrations.')
    output.mkdir(parents=True,exist_ok=False);records=[]
    for family,grids in [('original',case['grids']),('agglomerated',prepared['grids'])]:
        for grid in grids:
            grid_id=grid.get('id',grid.get('source_grid_id'))
            for fit,variant in case['variants'].items():
                result=audit(grid['mesh'],variant)
                file=output/f'{family}_{grid_id}_{fit}.json';write_json(file,result)
                records.append(dict(family=family,grid=grid_id,fit=fit,result_file=file.name,
                                    **{k:v for k,v in result.items() if k not in ('operator_per_day','face_flux_coefficients_m2_day','capacity_m2','neighbours','eigenvalues_per_day','dominant_mode')}))
    unchanged=hashes==dict(registration=sha256(registration),derivative=sha256(derivative))
    result=dict(records=records,source_sha256=hashes,source_unchanged=unchanged,
                implementation_identities_passed=unchanged and all(r['implementation_identities_passed'] for r in records),
                promotion_gate_passed=unchanged and all(r['promotion_gate_passed'] for r in records),
                ready_for_native_forward=False,adapter_sha256=sha256(__file__))
    write_json(output/'summary.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('registration','derivative','output'):parser.add_argument('--'+key,type=Path,required=True)
    args=parser.parse_args();r=study(args.registration,args.derivative,args.output)
    print('Operator cases:',len(r['records']),'identities:',r['implementation_identities_passed'],'promotion:',r['promotion_gate_passed'])
    if not r['implementation_identities_passed']:raise SystemExit('Operator implementation check failed; evidence retained.')


if __name__=='__main__':main()

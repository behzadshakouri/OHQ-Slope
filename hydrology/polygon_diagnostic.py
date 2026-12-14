"""Sealed native polygon-cell checks, NOT a rainfall adapter for skew cells."""
import copy
import hashlib
import itertools
import json
import math
from pathlib import Path

from hydrology.column import (DEFAULT, ENGINE, ROOT, initial_pressure, native_settings,
                              native_soil_block, run_engine, validate_column)
from validation.polygon_mesh import area_centroid, contains, preflight


def theta_at_pressure(spec, pressure):
    """Invert the pinned Soil law, rejecting its non-unique dry pressure cap."""
    if not math.isfinite(pressure) or pressure <= -10000:
        raise ValueError('Pressure must be finite and above the dry suction cap.')
    m = 1 - 1/spec['n']
    transition = -( .999**(-1/m)-1)**(1/spec['n'])/spec['alpha_per_m']
    if pressure < transition:
        se = (1 + (spec['alpha_per_m'] * -pressure)**spec['n'])**(-m)
    else:
        se = .999 + (pressure-transition)*spec['specific_storage_per_m']/spec['theta_sat']
    theta = spec['theta_res'] + se*(spec['theta_sat']-spec['theta_res'])
    candidate = dict(spec, initial_theta=theta)
    if not spec['theta_res'] < theta < 1 or abs(initial_pressure(candidate)-pressure) > 1e-8:
        raise ValueError('Pressure is outside the invertible native storage law.')
    return theta


def render_sealed(folder, polygon, columns, layers, *, spec=None, total_head_m=None,
                  flux_formulation='two_point', convex_cells=False):
    """Render sealed unit-thickness cells using native Soil and JSON links.

    Default two-point skew cells require constant total head. The separately
    selected corrected formulation is a sealed transient diagnostic only.
    No rain, drain, surface reservoir or FS coupling is supplied here.
    """
    spec = dict(dict(DEFAULT, rainfall_mm_h=0., rain_duration_h=0.,
                     formulation='cell_centred') if spec is None else spec)
    spec = validate_column(spec, spec['depth_m']/2)
    if (spec.get('rainfall_schedule') or spec['rainfall_mm_h'] != 0 or
            spec['base'] != 'sealed' or spec.get('surface_boundary', 'closed_ponding') != 'closed_ponding'):
        raise ValueError('Polygon diagnostic requires zero rainfall and sealed boundaries.')
    if total_head_m is not None and (isinstance(total_head_m, bool) or
            not isinstance(total_head_m, (int, float)) or not math.isfinite(total_head_m)):
        raise ValueError('Total head must be finite.')
    mesh = preflight(polygon, columns, layers, convex_cells=convex_cells)
    if not mesh['within_cell_budget']:
        raise ValueError('Polygon exceeds the unchanged 300-active-cell budget.')
    if flux_formulation not in ('two_point','corrected_diagnostic'):
        raise ValueError('Unknown polygon diagnostic flux formulation.')
    corrected = flux_formulation == 'corrected_diagnostic'
    if mesh['maximum_nonorthogonality_deg'] > 1e-5 and total_head_m is None and not corrected:
        raise ValueError('Skew-face transient flow is blocked pending a consistent native stencil.')
    geometry = None
    if corrected:
        from hydrology.polygon_flux import reconstruction
        geometry = reconstruction(mesh)
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    soil = copy.deepcopy(json.loads((ENGINE/'resources/unsaturated_soil.json').read_text())['Soil'])
    soil['head']['expression'] = 'centroid_z+pressure_head'
    soil['centroid_z'] = dict(type='value', unit='m', default='0', includeinoutput='true')
    # Preserve compressible native states without changing retention or storage.
    soil['theta']['criteria'] = 'theta_res<theta<1'
    link = copy.deepcopy(json.loads((ROOT/'components/lateral_diagnostics.json').read_text())['Column Centre Lateral Link'])
    link['flow']['expression'] = '(head.s-head.e)*K_eff/length*area'
    if corrected:
        probes = json.loads((ROOT/'components/polygon_flux.json').read_text())
        block_probe = probes['Polygon Gradient Probe']
        flux_probe = probes['Polygon Corrected Flux Probe']
        for name in ('ls_xx','ls_xz','ls_zz','gradient_x','gradient_z'):
            soil[name] = copy.deepcopy(block_probe[name])
        for name in ('ls_dx','ls_dz','gradient_rhs_x','gradient_rhs_z',
                     'tangent_x','tangent_z','normal_distance','face_area','darcy_flux'):
            link[name] = copy.deepcopy(flux_probe[name])
        link['darcy_flux']['expression'] = link['darcy_flux']['expression'].replace('conductivity','K_eff')
        link['flow']['expression'] = 'darcy_flux'
    template = folder/'polygon_sealed_components.json'
    template.write_text(json.dumps({'Polygon Diagnostic Soil': soil,
                                    'Polygon Diagnostic Link': link}, indent=2)+'\n')
    lines = [f'loadtemplate;filename={ENGINE}/resources/main_components.json',
             f'addtemplate;filename={template}']
    initial = {}
    for cell in mesh['cells']:
        k = cell['id']
        z = cell['centroid_m'][1]
        lo = min(p[1] for p in cell['polygon_m'])
        height = max(p[1] for p in cell['polygon_m']) - lo
        material = dict(spec)
        if total_head_m is not None:
            material['initial_theta'] = theta_at_pressure(spec, total_head_m-z)
        # area*depth is the exact polygon volume at unit out-of-plane thickness.
        line = native_soil_block(material, f'Cell{k}', cell['area_m2']/height, height, lo)
        lines.append(line.replace('type=Soil,', 'type=Polygon Diagnostic Soil,', 1)+f',centroid_z={z:.17g}')
        if corrected:
            lines[-1] += ',' + ','.join(f'{name}={geometry["cells"][k][name]:.17g}'
                                       for name in ('ls_xx','ls_xz','ls_zz'))
        initial.update({f'storage_{k}':cell['area_m2']*material['initial_theta'],
                        f'pressure_{k}':initial_pressure(material),
                        f'theta_{k}':material['initial_theta'],
                        f'head_{k}':z+initial_pressure(material)})
        for prefix, quantity in [('storage','Storage'),('pressure','pressure_head'),
                                 ('theta','theta'),('head','head')]:
            lines.append(f'create observation;type=Observation,name={prefix}_{k},object=Cell{k},'
                         f'expression={quantity},observed_data=,error_structure=normal,error_standard_deviation=1')
    for k, face in enumerate(mesh['internal_faces']):
        a,b = face['cells']
        lines.append(f'create link;type=Polygon Diagnostic Link,name=Face{k},from=Cell{a},to=Cell{b},'
                     f"area={face['length_m']:.17g},length={face['normal_distance_m']:.17g}")
        if corrected:
            lines[-1] += ',' + ','.join(f'{name}={geometry["faces"][k][name]:.17g}' for name in
                                       ('ls_dx','ls_dz','tangent_x','tangent_z','normal_distance','face_area'))
        lines.append(f'create observation;type=Observation,name=flow_{k},object=Face{k},'
                     'expression=flow,observed_data=,error_structure=normal,error_standard_deviation=1')
        initial[f'flow_{k}'] = 0. if total_head_m is not None else None
    lines.extend(native_settings(spec, centred=True))
    if corrected:
        # A corrected face depends on neighbours of both endpoints. Do not assume
        # the existing nearest-neighbour Jacobian graph covers this wider stencil.
        lines.extend(['setvalue;object=system,quantity=jacobian_assembly,value=Full',
                      'setvalue;object=system,quantity=update_jacobian_every_iteration,value=Yes'])
    model = folder/'polygon_sealed.ohq'
    model.write_text('\n'.join(lines)+'\n')
    return model, mesh, initial, spec


def sealed_trial(folder, polygon, columns, layers, *, spec, total_head_m=None,
                  flux_formulation='two_point', convex_cells=False):
    model, mesh, initial, spec = render_sealed(folder, polygon, columns, layers,
                                             spec=spec, total_head_m=total_head_m,
                                             flux_formulation=flux_formulation,convex_cells=convex_cells)
    raw = run_engine(model.parent, model)
    if set(raw) != set(initial):
        raise ValueError('Unexpected native polygon observations.')
    times = [t for t,_ in raw['storage_0']]
    if (not times or abs(times[0]) > 1e-10 or abs(times[-1]-spec['duration_h']) > 1e-7
            or any(b <= a for a,b in zip(times,times[1:]))
            or any([t for t,_ in series] != times for series in raw.values())
            or any(not math.isfinite(v) for series in raw.values() for _,v in series)):
        raise ValueError('Incomplete, non-finite or misaligned native polygon observations.')
    placeholders = all(abs(series[0][1]) < 1e-14 for series in raw.values())
    for name, value in initial.items():
        if value is None:  # Do not invent a time-zero rate for a transient test.
            continue
        if not placeholders and abs(raw[name][0][1]-value) > 1e-8:
            raise ValueError('Unexpected native initial state: '+name)
        raw[name][0] = (0., value)
    storage0 = math.fsum(v for name,v in initial.items() if name.startswith('storage_'))
    residual = max(abs(math.fsum(raw[f'storage_{c["id"]}'][i][1]
                                for c in mesh['cells'])-storage0) for i in range(len(times)))
    cell_ledger = [0.] * len(mesh['cells'])
    ledger_error = 0.
    for i in range(1,len(times)):
        dt_days = (times[i]-times[i-1])/24
        for k,face in enumerate(mesh['internal_faces']):
            exchange = dt_days*raw[f'flow_{k}'][i][1]
            a,b = face['cells']
            cell_ledger[a] -= exchange
            cell_ledger[b] += exchange
        ledger_error = max(ledger_error,max(abs(raw[f'storage_{k}'][i][1]-initial[f'storage_{k}']-change)
                                             for k,change in enumerate(cell_ledger)))
    result = dict(scope='Sealed diagnostic only; rainfall adapter remains blocked',
                  flux_formulation=flux_formulation,
                  mesh=mesh, raw=raw, total_head_m=total_head_m,
                  water_balance_max_residual_m3=residual,
                  per_cell_endpoint_ledger_max_residual_m3=ledger_error,
                  initial_storage_m3=storage0, model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
                  template_sha256=hashlib.sha256((model.parent/'polygon_sealed_components.json').read_bytes()).hexdigest())
    if total_head_m is not None:
        result['max_head_drift_m'] = max(abs(v-total_head_m) for name,series in raw.items()
                                         if name.startswith('head_') for _,v in series)
        result['max_face_flow_m3_day'] = max((abs(v) for name,series in raw.items()
                                              if name.startswith('flow_') for _,v in series[1:]), default=0.)
    return result


def sample_pressure(mesh, pressures, point, *, allow_extrapolation=False):
    """Local barycentric pressure reconstruction, with explicit boundary extrapolation.

    This is an affine-exact diagnostic, not a monotone/conservative field solver.
    Triangles must lie inside the soil polygon; never bridge air over a concavity.
    """
    if len(pressures) != len(mesh['cells']) or any(not math.isfinite(v) for v in pressures):
        raise ValueError('One finite pressure is required per polygon cell.')
    if len(point) != 2 or not all(math.isfinite(v) for v in point):
        raise ValueError('Probe coordinates must be finite.')
    if not any(contains(c['polygon_m'], point) for c in mesh['cells']):
        raise ValueError('Probe lies outside the physical soil polygon.')
    cells = sorted(mesh['cells'], key=lambda c: math.dist(c['centroid_m'], point))
    if math.dist(cells[0]['centroid_m'], point) < 1e-12:
        k = cells[0]['id']
        return dict(pressure_head_m=pressures[k], cell_ids=[k], weights=[1.], extrapolated=False)
    # A local stencil is intentional; a distant triangle across the slope is not a substitute.
    fallback = None
    for triple in itertools.combinations(cells[:12], 3):
        a,b,c = [item['centroid_m'] for item in triple]
        det = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(det) < 1e-12:
            continue
        # Verify the triangle lies in the union of mesh cells by exact area clipping.
        # All triangles are convex. Clip each soil cell against its three half planes.
        triangle_area = abs(det)/2
        overlap = 0.
        orientation = 1 if det > 0 else -1
        for cell in mesh['cells']:
            vertices = cell['polygon_m']
            for u,v in ((a,b),(b,c),(c,a)):
                clipped = []
                for p,q in zip(vertices, vertices[1:]+vertices[:1]):
                    dp = orientation*((v[0]-u[0])*(p[1]-u[1])-(v[1]-u[1])*(p[0]-u[0]))
                    dq = orientation*((v[0]-u[0])*(q[1]-u[1])-(v[1]-u[1])*(q[0]-u[0]))
                    if dp >= -1e-13: clipped.append(p)
                    if (dp >= -1e-13) != (dq >= -1e-13):
                        f = dp/(dp-dq)
                        clipped.append(tuple(p[k]+f*(q[k]-p[k]) for k in range(2)))
                vertices = clipped
            overlap += area_centroid(vertices)[0]
        if abs(overlap-triangle_area) > 1e-10*max(1.,triangle_area):
            continue
        w0 = ((b[1]-c[1])*(point[0]-c[0])+(c[0]-b[0])*(point[1]-c[1]))/det
        w1 = ((c[1]-a[1])*(point[0]-c[0])+(a[0]-c[0])*(point[1]-c[1]))/det
        weights = [w0,w1,1-w0-w1]
        ids = [item['id'] for item in triple]
        outside = min(weights) < -1e-10
        candidate = dict(pressure_head_m=math.fsum(pressures[k]*w for k,w in zip(ids,weights)),
                         cell_ids=ids, weights=weights, extrapolated=outside)
        if not outside:
            return candidate
        if fallback is None or min(weights) > min(fallback['weights']):
            fallback = candidate
    if allow_extrapolation and fallback is not None:
        return fallback
    raise ValueError('Probe lacks a local containing centroid triangle; explicit extrapolation or mesh refinement required.')

"""Read-only probe weights and aligned field projection; no flow simulation."""
import hashlib
import json
import math

from hydrology.native_grid import sample_at_probe

GRID_KEYS = ('column_cells', 'x_edges_m', 'cell_height_m', 'surface_elevation_m')


def geometry_sha256(run):
    return hashlib.sha256(json.dumps({k:run[k] for k in GRID_KEYS},
                                    sort_keys=True,allow_nan=False).encode()).hexdigest()


def probe_stencil(run, x_m, elevation_m):
    """Recover the existing default mapper's linear weights using cell basis fields.

    This identifies the production operator rather than introducing a new one.
    It uses the normal cell-centre bounds, without boundary-cell extension.
    """
    probe={k:run[k] for k in GRID_KEYS}
    probe['histories']=[[{'time_h':0.,'pressure_head_m':[0.]*n}]
                        for n in run['column_cells']]
    # Validate the coordinate before probing individual cells.
    sample_at_probe(probe,x_m,elevation_m)
    entries=[]
    for i,n in enumerate(run['column_cells']):
        for j in range(n):
            values=probe['histories'][i][0]['pressure_head_m']
            values[j]=1.
            weight=sample_at_probe(probe,x_m,elevation_m)[0]['pressure_head_m']
            values[j]=0.
            if abs(weight)>1e-14:
                entries.append({'column':i,'layer':j,'weight':weight,
                                'x_m':(run['x_edges_m'][i]+run['x_edges_m'][i+1])/2,
                                'elevation_m':run['surface_elevation_m'][i]-(j+.5)*run['cell_height_m']})
    if (not entries or any(e['weight']<0 for e in entries)
            or abs(math.fsum(e['weight'] for e in entries)-1)>1e-10):
        raise ValueError('Probe operator must have nonnegative weights summing to one.')
    return {'geometry_sha256':geometry_sha256(run),'position_m':[x_m,elevation_m],
            'policy':'production cell-centre mapper without boundary extension',
            'basis_weight_threshold':1e-14,'entries':entries}


def mapped_history(run, stencil, field='pressure_head_m'):
    if field not in ('pressure_head_m','theta'):
        raise ValueError('Choose pressure_head_m or theta.')
    if geometry_sha256(run)!=stencil['geometry_sha256']:
        raise ValueError('Stencil belongs to a different cell geometry.')
    entries=stencil['entries']
    if (not entries or any(not math.isfinite(e['weight']) or e['weight']<0 for e in entries)
            or abs(math.fsum(e['weight'] for e in entries)-1)>1e-10):
        raise ValueError('Invalid stencil weights.')
    times=[r['time_h'] for r in run['histories'][0]]
    if (not times or any(not math.isfinite(t) for t in times)
            or any(b<=a for a,b in zip(times,times[1:]))):
        raise ValueError('Probe fields need finite, increasing saved times.')
    for e in entries:
        i,j=e['column'],e['layer']
        if (type(i) is not int or type(j) is not int or not 0<=i<len(run['column_cells'])
                or not 0<=j<run['column_cells'][i]):
            raise ValueError('Stencil cell index outside grid.')
        rows=run['histories'][i]
        if len(rows)!=len(times) or any(not math.isfinite(b['time_h']) or abs(a-b['time_h'])>1e-9 for a,b in zip(times,rows)):
            raise ValueError('Probe fields must share saved times.')
    result=[]
    for k,t in enumerate(times):
        value=math.fsum(e['weight']*run['histories'][e['column']][k][field][e['layer']] for e in entries)
        if not math.isfinite(value):raise ValueError('Nonfinite mapped cell field.')
        result.append({'time_h':t,field:value})
    return result


def vertical_projection(fine, coarse):
    """Equal-volume-average fine pressure/theta onto aligned parent cells.

    The returned grid is a derived mapping field, with no native status,
    flux, storage or conservation ledger. It is not a simulation result.
    """
    ratio=coarse['cell_height_m']/fine['cell_height_m']
    factor=round(ratio)
    if factor<1 or abs(ratio-factor)>1e-10:
        raise ValueError('Vertical grids must have an integer aligned subdivision.')
    for key in ('x_edges_m','surface_elevation_m'):
        a,b=fine[key],coarse[key]
        if len(a)!=len(b) or any(abs(x-y)>1e-12 for x,y in zip(a,b)):
            raise ValueError('Projection requires identical horizontal edges and terraces.')
    if fine['column_cells']!=[n*factor for n in coarse['column_cells']]:
        raise ValueError('Fine cell counts do not align with parent columns.')
    if any(len(run['histories'])!=len(run['column_cells']) for run in (fine,coarse)):
        raise ValueError('Projection is missing column histories.')
    times=[r['time_h'] for r in fine['histories'][0]]
    if not times or any(not math.isfinite(t) for t in times) or any(b<=a for a,b in zip(times,times[1:])):
        raise ValueError('Projection needs finite, increasing saved times.')
    result={k:coarse[k] for k in GRID_KEYS}
    result['histories']=[]
    for fine_rows,coarse_rows,n in zip(fine['histories'],coarse['histories'],coarse['column_cells']):
        for rows in (fine_rows,coarse_rows):
            if len(rows)!=len(times) or any(not math.isfinite(r['time_h']) or abs(t-r['time_h'])>1e-9 for t,r in zip(times,rows)):
                raise ValueError('Projection fields must share saved times.')
        rows=[]
        for row in fine_rows:
            target={'time_h':row['time_h']}
            for field in ('pressure_head_m','theta'):
                values=row[field]
                if len(values)!=n*factor or any(not math.isfinite(v) for v in values):
                    raise ValueError('Incomplete or nonfinite fine-cell profile.')
                target[field]=[math.fsum(values[j*factor:(j+1)*factor])/factor for j in range(n)]
            rows.append(target)
        result['histories'].append(rows)
    result['diagnostic_projection']={'fine_geometry_sha256':geometry_sha256(fine),
        'coarse_geometry_sha256':geometry_sha256(coarse),'vertical_factor':factor,
        'method':'separate equal-volume arithmetic means of pressure head and theta; not a native solve'}
    return result


def first_upward_bracket(series, threshold, field='theta'):
    if not series or not math.isfinite(threshold):
        raise ValueError('A finite threshold and nonempty series are required.')
    if any(not math.isfinite(row['time_h']) or not math.isfinite(row[field]) for row in series):
        raise ValueError('Nonfinite crossing input.')
    if any(b['time_h']<=a['time_h'] for a,b in zip(series,series[1:])):
        raise ValueError('Crossing times must increase.')
    if series[0][field]>=threshold:
        return {'state':'already_above_at_start','threshold':threshold,
                'bracket_h':[series[0]['time_h'],series[0]['time_h']]}
    for a,b in zip(series,series[1:]):
        if a[field]<threshold<=b[field]:
            return {'state':'crossed','threshold':threshold,'bracket_h':[a['time_h'],b['time_h']]}
    return {'state':'not_reached','threshold':threshold,'bracket_h':None,
            'last_time_h':series[-1]['time_h'],'maximum_observed':max(r[field] for r in series)}

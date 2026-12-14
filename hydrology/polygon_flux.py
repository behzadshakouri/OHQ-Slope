"""Least-squares nonorthogonal flux assembly and frozen-field native checks.

No transient solver, nonlinear Soil coupling or rainfall adapter is enabled.
"""
import hashlib
import json
import math
from pathlib import Path

from hydrology.column import DEFAULT, ENGINE, ROOT, native_settings, run_engine


def reconstruction(mesh):
    """Geometry-only inverse-distance least squares; reject rank-deficient stars."""
    if not mesh['within_cell_budget']:
        raise ValueError('Keep the existing 300-active-cell bound.')
    moments = [[0.,0.,0.,0] for _ in mesh['cells']]
    faces = []
    for face in mesh['internal_faces']:
        source,target = face['cells']
        u,v = [mesh['cells'][k]['centroid_m'] for k in (source,target)]
        dx,dz = [v[j]-u[j] for j in (0,1)]
        distance2 = dx*dx+dz*dz
        a,b = face['endpoints_m']
        length = math.dist(a,b)
        nx,nz = (b[1]-a[1])/length, -(b[0]-a[0])/length
        if nx*dx+nz*dz < 0: nx,nz = -nx,-nz
        dn = nx*dx+nz*dz
        if distance2 <= 0 or dn <= 1e-12:
            raise ValueError('Degenerate centroid/face geometry.')
        for k in (source,target):
            moments[k][0] += dx*dx/distance2
            moments[k][1] += dx*dz/distance2
            moments[k][2] += dz*dz/distance2
            moments[k][3] += 1
        faces.append(dict(cells=[source,target],ls_dx=dx/distance2,ls_dz=dz/distance2,
                          tangent_x=dx-dn*nx,tangent_z=dz-dn*nz,normal_distance=dn,
                          face_area=length,normal=[nx,nz]))
    cells = []
    for xx,xz,zz,degree in moments:
        det = xx*zz-xz*xz
        if degree < 2 or det <= 1e-12*(xx+zz)**2:
            raise ValueError('Rank-deficient local head-gradient stencil; no silent regularization.')
        # OHQ suffix .v is an arithmetic average, hence multiply inverse M by degree.
        cells.append(dict(ls_xx=degree*zz/det,ls_xz=-degree*xz/det,ls_zz=degree*xx/det,
                          degree=degree,moment_determinant=det))
    return dict(cells=cells,faces=faces)


def frozen_head_trial(folder, mesh, heads, *, conductivity=1.):
    """Evaluate native JSON gradients/fluxes for a supplied frozen head field.

    A zero flow balance keeps the probe alive in OHQ; darcy_flux is an observed
    diagnostic expression, not applied water exchange. No analytical gradient
    is supplied to the renderer.
    """
    if len(heads) != len(mesh['cells']) or any(not math.isfinite(h) for h in heads):
        raise ValueError('One finite total head per cell is required.')
    if (isinstance(conductivity,bool) or not isinstance(conductivity,(int,float))
            or not math.isfinite(conductivity) or conductivity <= 0):
        raise ValueError('Conductivity must be finite and positive.')
    geometry = reconstruction(mesh)
    folder = Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=True)
    template = ROOT/'components/polygon_flux.json'
    lines = [f'loadtemplate;filename={ENGINE}/resources/main_components.json',
             f'addtemplate;filename={template}']
    def observe(name,obj,quantity):
        lines.append(f'create observation;type=Observation,name={name},object={obj},'
                     f'expression={quantity},observed_data=,error_structure=normal,error_standard_deviation=1')
    for k,(head,cell) in enumerate(zip(heads,geometry['cells'])):
        fields=','.join(f'{name}={cell[name]:.17g}' for name in ('ls_xx','ls_xz','ls_zz'))
        lines.append(f'create block;type=Polygon Gradient Probe,name=Cell{k},head={head:.17g},{fields}')
        for name in ('head','gradient_x','gradient_z'): observe(f'{name}_{k}',f'Cell{k}',name)
    for k,face in enumerate(geometry['faces']):
        a,b=face['cells']
        fields=','.join(f'{name}={face[name]:.17g}' for name in
                        ('ls_dx','ls_dz','tangent_x','tangent_z','normal_distance','face_area'))
        lines.append(f'create link;type=Polygon Corrected Flux Probe,name=Face{k},'
                     f'from=Cell{a},to=Cell{b},{fields},conductivity={conductivity:.17g}')
        for name in ('darcy_flux','uncorrected_flux'): observe(f'{name}_{k}',f'Face{k}',name)
    spec=dict(DEFAULT, duration_h=.25,solver_step_h=.05)
    lines.extend(native_settings(spec,centred=True))
    model=folder/'frozen_head.ohq'
    model.write_text('\n'.join(lines)+'\n')
    raw=run_engine(folder,model)
    expected={f'{name}_{k}' for k in range(len(heads)) for name in ('head','gradient_x','gradient_z')}
    expected.update(f'{name}_{k}' for k in range(len(geometry['faces'])) for name in ('darcy_flux','uncorrected_flux'))
    times=[t for t,_ in raw.get('head_0',[])]
    if (set(raw)!=expected or len(times)<2 or abs(times[0])>1e-10 or
            abs(times[-1]-.25)>1e-8 or any(b<=a for a,b in zip(times,times[1:])) or
            any([t for t,_ in values]!=times for values in raw.values()) or
            any(not math.isfinite(v) for values in raw.values() for _,v in values)):
        raise ValueError('Missing, non-finite or misaligned frozen-field observations.')
    if max(abs(value-heads[k]) for k in range(len(heads)) for _,value in raw[f'head_{k}'][1:])>1e-10:
        raise ValueError('Native head probes did not retain the supplied frozen field.')
    return dict(scope='Frozen-field native expression evaluation; flow=0, no applied Darcy exchange',
                geometry=geometry,heads=heads,conductivity_m_day=conductivity,raw=raw,
                initial_placeholder_excluded=True,
                model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
                component_sha256=hashlib.sha256(template.read_bytes()).hexdigest())

"""Read-only polygon/grid preflight; does not render or solve an OHQ model."""
import math


def clip(polygon, axis, bound, keep_above):
    """Clip a simple polygon to one Cartesian half plane."""
    result = []
    if not polygon:
        return result
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        da, db = a[axis] - bound, b[axis] - bound
        inside_a = da >= -1e-13 if keep_above else da <= 1e-13
        inside_b = db >= -1e-13 if keep_above else db <= 1e-13
        if inside_a:
            result.append(tuple(a))
        if inside_a != inside_b:
            fraction = da / (da - db)
            point = [a[k] + fraction * (b[k] - a[k]) for k in range(2)]
            point[axis] = bound
            result.append(tuple(point))
    clean = []
    for point in result:
        if not clean or math.dist(point, clean[-1]) > 1e-12:
            clean.append(point)
    if len(clean) > 1 and math.dist(clean[0], clean[-1]) < 1e-12:
        clean.pop()
    # Clipping at a concave corner may leave a retraced zero-area segment.
    # Remove collinear middle points, including such reversed spikes.
    changed=True
    while changed and len(clean)>=3:
        changed=False
        for i,b in enumerate(clean):
            a,c=clean[i-1],clean[(i+1)%len(clean)]
            if abs((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]))<1e-14:
                clean.pop(i)
                changed=True
                break
    return clean


def area_centroid(polygon):
    if len(polygon) < 3:
        return 0., None
    cross = [a[0]*b[1] - b[0]*a[1]
             for a, b in zip(polygon, polygon[1:] + polygon[:1])]
    twice = math.fsum(cross)
    if abs(twice) < 1e-14:
        return 0., None
    centre = [math.fsum((a[k]+b[k])*v for a, b, v in
                       zip(polygon, polygon[1:]+polygon[:1], cross))/(3*twice)
              for k in range(2)]
    return abs(twice)/2, centre


def rectangle_clip(polygon, left, right, bottom, top):
    for axis, bound, above in [(0,left,True),(0,right,False),
                               (1,bottom,True),(1,top,False)]:
        polygon = clip(polygon, axis, bound, above)
    return polygon


def contains(polygon, point):
    x, z = point
    inside = False
    for a, b in zip(polygon, polygon[1:]+polygon[:1]):
        length = math.dist(a, b)
        cross = (x-a[0])*(b[1]-a[1]) - (z-a[1])*(b[0]-a[0])
        if (length and abs(cross) < 1e-11*length
                and min(a[0],b[0])-1e-11 <= x <= max(a[0],b[0])+1e-11
                and min(a[1],b[1])-1e-11 <= z <= max(a[1],b[1])+1e-11):
            return True
        if (a[1] > z) != (b[1] > z):
            if x < a[0]+(z-a[1])*(b[0]-a[0])/(b[1]-a[1]):
                inside = not inside
    return inside


def convex_parts(polygon):
    """Split an x-monotone clipped profile at vertex x coordinates if concave."""
    def convex(vertices):
        turns=[(b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])
               for a,b,c in zip(vertices,vertices[1:]+vertices[:1],vertices[2:]+vertices[:2])]
        return not (any(t>1e-12 for t in turns) and any(t< -1e-12 for t in turns))
    if convex(polygon):return [polygon]
    xs=sorted(set(p[0] for p in polygon));lo=min(p[1] for p in polygon);hi=max(p[1] for p in polygon)
    parts=[rectangle_clip(polygon,a,b,lo,hi) for a,b in zip(xs,xs[1:])]
    parts=[p for p in parts if area_centroid(p)[0]>1e-13]
    if (not parts or any(not convex(p) for p in parts) or
            abs(sum(area_centroid(p)[0] for p in parts)-area_centroid(polygon)[0])>1e-10):
        raise ValueError('Unsupported concave cell; convex profile partition failed.')
    return parts


def face_topology(cells):
    """Pair full/split axis faces of a polygon-cell partition.

    Non-axis faces may be paired as complete segments; arbitrary non-axis
    T-junctions are not supplied by the current Cartesian clipping workflow.
    """
    if any(c['id']!=i for i,c in enumerate(cells)):
        raise ValueError('Cell IDs must match contiguous topology indices.')
    faces = {}
    # A polygon corner on a grid line can split one Cartesian face into a
    # shared part and an exterior part. Split at every vertex before pairing.
    by_x, by_z = {}, {}
    for cell in cells:
        for x,z in cell['polygon_m']:
            by_x.setdefault(round(x,12),set()).add(round(z,12))
            by_z.setdefault(round(z,12),set()).add(round(x,12))
    for cell in cells:
        vertices=cell['polygon_m']
        for a,b in zip(vertices,vertices[1:]+vertices[:1]):
            a,b=tuple(round(v,12) for v in a),tuple(round(v,12) for v in b)
            if a[0]==b[0]:
                points=[(a[0],z) for z in sorted(by_x[a[0]]) if min(a[1],b[1])<=z<=max(a[1],b[1])]
            elif a[1]==b[1]:
                points=[(x,a[1]) for x in sorted(by_z[a[1]]) if min(a[0],b[0])<=x<=max(a[0],b[0])]
            else:
                points=[a,b]
            for u,v in zip(points,points[1:]):
                faces.setdefault(tuple(sorted((u,v))),[]).append(cell['id'])
    internal, boundary = [], []
    for (a,b), owners in faces.items():
        length = math.dist(a,b)
        if len(owners) == 2:
            u,v = (cells[k]['centroid_m'] for k in owners)
            delta = [v[k]-u[k] for k in range(2)]
            normal_distance = abs(delta[0]*(b[1]-a[1])-delta[1]*(b[0]-a[0]))/length
            angle = math.degrees(math.acos(min(1.,normal_distance/math.dist(u,v))))
            normal=[(b[1]-a[1])/length,-(b[0]-a[0])/length]
            if sum(normal[k]*delta[k] for k in range(2))<0:
                normal=[-v for v in normal]
            # K=1 and H=x or H=z: exact normal flux per face length is
            # -normal[k]. A projected-distance two-point stencil gives
            # -delta[k]/normal_distance. This tests geometry, not OHQ.
            affine_error=max(abs(delta[k]/normal_distance-normal[k]) for k in range(2))
            internal.append(dict(cells=owners,endpoints_m=[a,b],length_m=length,
                                 centroid_distance_m=math.dist(u,v),
                                 normal_distance_m=normal_distance,nonorthogonality_deg=angle,
                                 two_point_affine_flux_error_per_unit_face=affine_error))
        elif len(owners) == 1:
            boundary.append(dict(cell=owners[0],endpoints_m=[a,b],length_m=length,
                                 horizontal_projection_m=abs(b[0]-a[0])))
        else:
            raise ValueError('Nonmanifold face ownership.')
    return internal, boundary


def preflight(polygon, columns, layers, probes=None, cell_limit=300, *, convex_cells=False,
              x_edges=None, z_edges=None):
    """Return exact clipped geometry, shared faces and centroid skew diagnostics.

    Intended for a single x-monotone soil section. Cells are
    polygon intersections, NOT inputs supported by the current native renderer.
    Optional explicit edges align physical material interfaces without moving
    the polygon. Uniform-grid behavior remains the default.
    """
    polygon = [tuple(p) for p in polygon]
    if type(convex_cells) is not bool:
        raise ValueError('convex_cells must be boolean.')
    if (len(polygon) < 3 or any(len(p) != 2 or not all(math.isfinite(v) for v in p)
                               for p in polygon)):
        raise ValueError('Expected a finite two-dimensional polygon.')
    if any(type(n) is not int or not 1 <= n <= limit
           for n, limit in ((columns,32),(layers,64),(cell_limit,300))):
        raise ValueError('Grid must respect 32 columns, 64 layers and 300-cell limit.')
    total, _ = area_centroid(polygon)
    if total <= 0:
        raise ValueError('Polygon has no area.')
    left, right = min(p[0] for p in polygon), max(p[0] for p in polygon)
    bottom, top = min(p[1] for p in polygon), max(p[1] for p in polygon)
    dx, dz = (right-left)/columns, (top-bottom)/layers
    explicit = x_edges is not None or z_edges is not None
    def grid_edges(values, count, lo, hi):
        if values is None:
            step=(hi-lo)/count
            return [lo+i*step for i in range(count+1)]
        if (len(values)!=count+1 or any(isinstance(v,bool) or not isinstance(v,(int,float))
                or not math.isfinite(v) for v in values) or any(b<=a for a,b in zip(values,values[1:]))
                or abs(values[0]-lo)>1e-10 or abs(values[-1]-hi)>1e-10):
            raise ValueError('Explicit edges must strictly increase across the physical polygon bounds.')
        return [lo,*values[1:-1],hi]
    xe, ze = grid_edges(x_edges,columns,left,right), grid_edges(z_edges,layers,bottom,top)
    cells = []
    for i in range(columns):
        for j in range(layers):
            vertices = rectangle_clip(polygon, xe[i],xe[i+1],ze[j],ze[j+1])
            area, centre = area_centroid(vertices)
            if area <= 1e-13:
                continue
            for part in convex_parts(vertices) if convex_cells else [vertices]:
                part_area,part_centre=area_centroid(part)
                index = len(cells)
                cells.append(dict(id=index,column=i,layer_from_base=j,polygon_m=part,
                                  area_m2=part_area,centroid_m=part_centre,
                                  box_fraction=part_area/((xe[i+1]-xe[i])*(ze[j+1]-ze[j]) if explicit else dx*dz)))
    internal, boundary = face_topology(cells)
    summed = math.fsum(c['area_m2'] for c in cells)
    perimeter = math.fsum(math.dist(a,b) for a,b in zip(polygon,polygon[1:]+polygon[:1]))
    boundary_length = math.fsum(f['length_m'] for f in boundary)
    if abs(summed-total) > 1e-10 or abs(boundary_length-perimeter) > 1e-9:
        raise ValueError('Partition fails area or shared/exterior face closure.')
    mapping = {}
    for name, point in (probes or {}).items():
        owners = [c['id'] for c in cells if contains(c['polygon_m'],point)]
        if not contains(polygon,point) or not owners:
            raise ValueError('Probe outside the physical polygon: '+name)
        mapping[name] = dict(position_m=point,containing_cells=owners,
                             interpolation_defined=False)
    return dict(scope='Geometry only; no native forward model or pressure interpolation',
                native_renderer_supported=False,convex_cells=convex_cells,columns=columns,layers=layers,
                active_cells=len(cells),within_cell_budget=len(cells)<=cell_limit,
                polygon_area_m2=total,partition_area_m2=summed,
                area_closure_error_m2=summed-total,
                boundary_length_error_m=boundary_length-perimeter,
                minimum_box_fraction=min(c['box_fraction'] for c in cells),
                maximum_nonorthogonality_deg=max((f['nonorthogonality_deg'] for f in internal),default=0.),
                nonorthogonal_faces=sum(f['nonorthogonality_deg']>1e-5 for f in internal),
                maximum_two_point_affine_flux_error_per_unit_face=max(
                    (f['two_point_affine_flux_error_per_unit_face'] for f in internal),default=0.),
                cells=cells,internal_faces=internal,boundary_faces=boundary,probes=mapping,
                **({'grid_edges_m':dict(x_m=xe,z_m=ze)} if explicit else {}))


def staircase_difference(polygon, x_edges, heights):
    """Exact area of symmetric difference, so cancellation cannot hide shape error."""
    if (len(x_edges)!=len(heights)+1 or not heights or
            any(b<=a for a,b in zip(x_edges,x_edges[1:])) or
            any(not math.isfinite(v) for v in [*x_edges,*heights])):
        raise ValueError('Invalid staircase edges/heights.')
    left,right=min(p[0] for p in polygon),max(p[0] for p in polygon)
    bottom=min(p[1] for p in polygon)
    if abs(x_edges[0]-left)>1e-10 or abs(x_edges[-1]-right)>1e-10 or any(h<=bottom for h in heights):
        raise ValueError('Staircase must span polygon width above the same base.')
    true_area=area_centroid(polygon)[0]
    stair_area=math.fsum((b-a)*(h-bottom) for a,b,h in zip(x_edges,x_edges[1:],heights))
    overlap=math.fsum(area_centroid(rectangle_clip(polygon,a,b,bottom,h))[0]
                      for a,b,h in zip(x_edges,x_edges[1:],heights))
    return dict(polygon_area_m2=true_area,staircase_area_m2=stair_area,
                signed_area_error_m2=stair_area-true_area,
                symmetric_difference_area_m2=max(0.,true_area+stair_area-2*overlap))

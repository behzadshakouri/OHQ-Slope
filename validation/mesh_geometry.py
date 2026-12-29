"""Mesh / boundary-group / monitoring-point geometry, reusable across capabilities.

Reads the delivered mesh_nodes.csv, mesh_elements.csv, mesh_boundary_edges.csv
and monitoring_points.csv (Milad_delivery_2026-12-20/.../Calibration_package_final)
directly. These CSVs are the already-computed mesh and its boundary grouping;
nothing here regenerates a mesh.

Why not run the original figs12.py: it loads a legacy absolute-path pickle
('/home/claude/w9/f1_final.pkl') that is not among the delivered files -- not
fabricated here. lattice.py/twozone.py (the mesh generator) stay out of scope
too: they import missing 'gradmesh'/'regularize' helper modules from another
missing path, and twozone.py additionally needs the 'gmsh' package -- real,
undischarged dependencies, consistent with this script's existing
'retain externally: mesh construction; missing helper modules' role note in
validation/external_cases.py. This module instead reproduces figs12.py's own
*visualization* (mesh + colour-coded boundary groups + monitoring points) by
reading the mesh's own already-delivered, already-reviewed CSV output -- the
same scope figs12.py's role note anticipates ('replace later: plots consume
normalized histories'). The monitoring-point coordinates are independently
checked against figs12.py's own placement formula in the test suite; see
test_mesh_geometry.py::test_known_monitoring_points_match_figs12_formula.

Boundary-condition semantics (rain function 1/2, total head, no flux, THR) are
plotted as supplied, not reinterpreted.
"""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection

from validation.reference_history import sha256, write_json
from validation.external_cases import new_output

SCHEMA = 'ohq-slope.mesh-geometry.v1'
INPUT_FILES = ('mesh_nodes.csv', 'mesh_elements.csv', 'mesh_boundary_edges.csv',
               'monitoring_points.csv')

# Group -> colour and the zoomed-view window, copied from the original
# figs12.py so the two are visually comparable; not re-derived here.
GROUP_COLORS = {'slope': '#d55e00', 'crest': '#0072b2', 'bench': '#0072b2',
                'rhead': '#009e73', 'lhead': '#009e73', 'thr': '#e69f00',
                'noflux': '#999999'}
FULL_VIEW = (-3, 128, -3, 68)
DETAIL_VIEW = (38, 80, 36, 68)


def load_geometry(source):
    """Read the four delivered CSVs; reject unknown groups or dangling node ids."""
    source = Path(source).resolve()
    for name in INPUT_FILES:
        if not (source / name).is_file():
            raise ValueError(f'Missing mesh input: {name}')

    nodes = {}
    with (source / 'mesh_nodes.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            nodes[int(r['node_id'])] = (float(r['x_m']), float(r['y_m']))
    if not nodes:
        raise ValueError('mesh_nodes.csv has no rows.')

    elements = []
    with (source / 'mesh_elements.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            tri = (int(r['node1']), int(r['node2']), int(r['node3']))
            if len(set(tri)) != 3:
                raise ValueError(f'Degenerate element {r["element_id"]}: repeated node id.')
            elements.append(tri)
    if not elements:
        raise ValueError('mesh_elements.csv has no rows.')

    boundary = []
    with (source / 'mesh_boundary_edges.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            if r['node1'] == r['node2']:
                raise ValueError('Boundary edge has identical endpoints.')
            boundary.append(dict(group=r['group'], boundary_condition=r['boundary_condition'],
                                  node1=int(r['node1']), node2=int(r['node2'])))
    if not boundary:
        raise ValueError('mesh_boundary_edges.csv has no rows.')

    points = []
    with (source / 'monitoring_points.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            points.append(dict(point=r['point'], x=float(r['x_m']), y=float(r['y_m'])))
    if not points:
        raise ValueError('monitoring_points.csv has no rows.')

    unknown_groups = sorted({b['group'] for b in boundary} - set(GROUP_COLORS))
    if unknown_groups:
        raise ValueError(f'Unrecognized boundary group(s): {unknown_groups}')

    referenced = {n for tri in elements for n in tri}
    referenced |= {b['node1'] for b in boundary} | {b['node2'] for b in boundary}
    dangling = sorted(referenced - set(nodes))
    if dangling:
        raise ValueError(f'Element/boundary references node id(s) absent from mesh_nodes.csv: {dangling[:10]}')

    return dict(nodes=nodes, elements=elements, boundary=boundary, points=points)


def _edge_segments(nodes, pairs):
    return [(nodes[a], nodes[b]) for a, b in pairs]


def _draw(ax, geometry, view):
    nodes = geometry['nodes']
    mesh_edges = set()
    for a, b, c in geometry['elements']:
        for u, v in ((a, b), (b, c), (c, a)):
            mesh_edges.add((u, v) if u < v else (v, u))
    ax.add_collection(LineCollection(_edge_segments(nodes, mesh_edges), colors='#555', linewidths=0.3))
    by_group = {}
    for b in geometry['boundary']:
        by_group.setdefault(b['group'], []).append((b['node1'], b['node2']))
    for group, pairs in by_group.items():
        ax.add_collection(LineCollection(_edge_segments(nodes, pairs), colors=GROUP_COLORS[group], linewidths=2))
    xs = [p['x'] for p in geometry['points']]
    ys = [p['y'] for p in geometry['points']]
    ax.plot(xs, ys, 'o', ms=5.5, mfc='#d62728', mec='k', mew=0.6)
    for p in geometry['points']:
        ax.annotate(p['point'], (p['x'], p['y']), xytext=(4, 4), textcoords='offset points', fontsize=7)
    ax.set_aspect('equal')
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.set_xlabel('x (m)')
    ax.set_ylabel('y (m)')
    ax.set_xlim(view[0], view[1])
    ax.set_ylim(view[2], view[3])


def render(geometry, output):
    """Write mesh_overview.png (full extent) and mesh_detail.png (zoomed), one figure each."""
    output = Path(output)
    paths = {}
    for name, view, title in (
        ('mesh_overview.png', FULL_VIEW, 'Mesh, boundary groups and monitoring points'),
        ('mesh_detail.png', DETAIL_VIEW, 'Monitoring-point neighbourhood (zoomed)'),
    ):
        fig, ax = plt.subplots(figsize=(7.5, 5.5))
        _draw(ax, geometry, view)
        ax.set_title(title, fontsize=9)
        fig.tight_layout()
        path = output / name
        fig.savefig(path, dpi=150)
        plt.close(fig)
        paths[name] = path
    return paths


def write_manifest(output, source, geometry):
    boundary_counts = {}
    for b in geometry['boundary']:
        boundary_counts[b['group']] = boundary_counts.get(b['group'], 0) + 1
    manifest = dict(
        schema=SCHEMA,
        source=str(source),
        source_sha256={name: sha256(Path(source) / name) for name in INPUT_FILES},
        counts=dict(nodes=len(geometry['nodes']), elements=len(geometry['elements']),
                    boundary_edges=len(geometry['boundary']), monitoring_points=len(geometry['points']),
                    boundary_edges_by_group=boundary_counts),
    )
    write_json(output / 'manifest.json', manifest)
    return manifest


def build_mesh_report(source, output):
    source = Path(source).resolve()
    geometry = load_geometry(source)
    output = new_output(output, source=source)
    manifest = write_manifest(output, source, geometry)
    paths = render(geometry, output)
    return dict(manifest=manifest, plots={name: str(p) for name, p in paths.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--source', required=True, help='Extracted Calibration_package_final folder')
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    try:
        report = build_mesh_report(args.source, args.output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()

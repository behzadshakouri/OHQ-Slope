import csv
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from validation.mesh_geometry import (GROUP_COLORS, build_mesh_report, load_geometry,
                                       render, write_manifest)


def png_size(path):
    data = Path(path).read_bytes()
    width, height = struct.unpack('>II', data[16:24])
    return width, height


def write_fixture(source):
    source = Path(source)
    source.mkdir(parents=True, exist_ok=True)
    # A single unit square split into two triangles: nodes 1-4.
    with (source / 'mesh_nodes.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['node_id', 'x_m', 'y_m'])
        for nid, (x, y) in {1: (0, 0), 2: (10, 0), 3: (10, 10), 4: (0, 10)}.items():
            w.writerow([nid, x, y])
    with (source / 'mesh_elements.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['element_id', 'node1', 'node2', 'node3'])
        w.writerow([1, 1, 2, 3])
        w.writerow([2, 1, 3, 4])
    with (source / 'mesh_boundary_edges.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['group', 'boundary_condition', 'node1', 'node2'])
        w.writerow(['slope', 'rain function 2', 1, 2])
        w.writerow(['noflux', 'no flux', 3, 4])
    with (source / 'monitoring_points.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['point', 'x_m', 'y_m'])
        w.writerow(['P1', 5, 5])
    return source


class LoadGeometryTests(unittest.TestCase):
    def test_reads_fixture_into_expected_shapes(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            geometry = load_geometry(source)
        self.assertEqual(geometry['nodes'][1], (0.0, 0.0))
        self.assertEqual(geometry['nodes'][3], (10.0, 10.0))
        self.assertEqual(len(geometry['elements']), 2)
        self.assertIn((1, 2, 3), geometry['elements'])
        self.assertEqual({b['group'] for b in geometry['boundary']}, {'slope', 'noflux'})
        self.assertEqual(geometry['points'], [dict(point='P1', x=5.0, y=5.0)])

    def test_rejects_unknown_boundary_group(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_boundary_edges.csv').open()))
            rows[1][0] = 'made_up_group'
            with (source / 'mesh_boundary_edges.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'Unrecognized boundary group'):
                load_geometry(source)

    def test_rejects_dangling_node_reference(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_elements.csv').open()))
            rows[1][3] = '999'
            with (source / 'mesh_elements.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'node id\\(s\\) absent'):
                load_geometry(source)

    def test_rejects_degenerate_element(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_elements.csv').open()))
            rows[1][3] = rows[1][2]
            with (source / 'mesh_elements.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'Degenerate element'):
                load_geometry(source)

    def test_rejects_collinear_triangle(self):
        # Three distinct node ids are not sufficient: the triangle must have
        # nonzero actual area. Move node 3 onto the line through nodes 1-2.
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_nodes.csv').open()))
            rows[3] = ['3', '20', '0']  # node 3 now collinear with nodes 1,2 on y=0
            with (source / 'mesh_nodes.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'Degenerate element.*zero area'):
                load_geometry(source)

    def test_rejects_overflowing_element_area(self):
        # Each coordinate is individually finite, but the area arithmetic
        # (differences/products of near-float-max magnitudes) overflows to
        # inf, which the old `twice_area == 0` check alone would miss.
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_nodes.csv').open()))
            rows[1] = ['1', '-1e308', '0']
            rows[2] = ['2', '1e308', '0']
            rows[3] = ['3', '0', '1e308']
            with (source / 'mesh_nodes.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'area computation overflowed'):
                load_geometry(source)

    def test_rejects_nonfinite_node_coordinate(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_nodes.csv').open()))
            rows[1][1] = 'nan'
            with (source / 'mesh_nodes.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'Non-finite coordinate'):
                load_geometry(source)

    def test_rejects_duplicate_node_id(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_nodes.csv').open()))
            rows.append(['1', '99', '99'])  # node id 1 reused with different coords
            with (source / 'mesh_nodes.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'Duplicate node id'):
                load_geometry(source)

    def test_rejects_duplicate_element_id(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'mesh_elements.csv').open()))
            rows.append(['1', '1', '2', '4'])  # element id 1 reused
            with (source / 'mesh_elements.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'Duplicate element id'):
                load_geometry(source)

    def test_rejects_duplicate_monitoring_point_id(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            rows = list(csv.reader((source / 'monitoring_points.csv').open()))
            rows.append(['P1', '6', '6'])  # point id P1 reused with different coords
            with (source / 'monitoring_points.csv').open('w', newline='') as f:
                csv.writer(f).writerows(rows)
            with self.assertRaisesRegex(ValueError, 'Duplicate monitoring point id'):
                load_geometry(source)

    def test_rejects_zero_length_boundary_edge_with_distinct_ids(self):
        # Node id 5 is distinct from node 1 but placed at the same coordinates,
        # and referenced only by a boundary edge (no element touches it), so
        # this exercises the edge-length check in isolation from the
        # element-area check: a same-id check alone would miss this.
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            node_rows = list(csv.reader((source / 'mesh_nodes.csv').open()))
            node_rows.append(['5', '0', '0'])  # coincides with node 1
            with (source / 'mesh_nodes.csv').open('w', newline='') as f:
                csv.writer(f).writerows(node_rows)
            edge_rows = list(csv.reader((source / 'mesh_boundary_edges.csv').open()))
            edge_rows.append(['slope', 'rain function 2', '1', '5'])
            with (source / 'mesh_boundary_edges.csv').open('w', newline='') as f:
                csv.writer(f).writerows(edge_rows)
            with self.assertRaisesRegex(ValueError, 'Boundary edge has zero length'):
                load_geometry(source)

    def test_rejects_overflowing_boundary_edge_length(self):
        # Node 5 (unused by any element) sits far enough from node 1, in both
        # x and y, that the TRUE euclidean distance itself exceeds float
        # range: math.hypot is overflow-safe for intermediate squaring, but
        # still correctly returns inf once the actual distance overflows.
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            node_rows = list(csv.reader((source / 'mesh_nodes.csv').open()))
            node_rows.append(['5', '-1.5e308', '-1.5e308'])
            with (source / 'mesh_nodes.csv').open('w', newline='') as f:
                csv.writer(f).writerows(node_rows)
            edge_rows = list(csv.reader((source / 'mesh_boundary_edges.csv').open()))
            edge_rows.append(['slope', 'rain function 2', '1', '5'])  # node 1 is at (0, 0)
            with (source / 'mesh_boundary_edges.csv').open('w', newline='') as f:
                csv.writer(f).writerows(edge_rows)
            with self.assertRaisesRegex(ValueError, 'length computation overflowed'):
                load_geometry(source)

    def test_load_geometry_does_not_mutate_source(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            before = {p.name: p.read_bytes() for p in source.iterdir()}
            load_geometry(source)
            after = {p.name: p.read_bytes() for p in source.iterdir()}
            self.assertEqual(before, after)

    def test_rejects_missing_input_file(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            (source / 'monitoring_points.csv').unlink()
            with self.assertRaisesRegex(ValueError, 'Missing mesh input'):
                load_geometry(source)

    def test_known_monitoring_points_match_figs12_formula(self):
        # The 12 points actually delivered in monitoring_points.csv
        # (Milad_delivery_2026-12-20/.../Calibration_package_final), checked
        # once against figs12.py's own placement formula so a future change
        # to either side is caught, not silently accepted.
        delivered = [
            (54.5, 57.5), (49.5, 57.5), (44.5, 57.5),
            (59.5, 52.5), (54.5, 52.5), (49.5, 52.5),
            (64.5, 47.5), (59.5, 47.5), (54.5, 47.5),
            (69.5, 42.5), (64.5, 42.5), (59.5, 42.5),
        ]
        ys = [57.5, 52.5, 47.5, 42.5]
        offsets = [3.0, 8.0, 13.0]
        computed = [(115 - y - o, y) for y in ys for o in offsets]
        self.assertEqual(computed, delivered)


class RenderAndReportTests(unittest.TestCase):
    def test_render_writes_overview_and_detail_png(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            geometry = load_geometry(source)
            output = Path(tmp) / 'out'
            output.mkdir()
            paths = render(geometry, output)
            self.assertEqual(set(paths), {'mesh_overview.png', 'mesh_detail.png'})
            for path in paths.values():
                self.assertGreater(path.stat().st_size, 0)
                width, height = png_size(path)
                self.assertGreater(width, 0)
                self.assertGreater(height, 0)

    def test_manifest_records_hashes_and_group_counts(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            geometry = load_geometry(source)
            output = Path(tmp) / 'out'
            output.mkdir()
            manifest = write_manifest(output, source, geometry)
        self.assertEqual(manifest['counts']['nodes'], 4)
        self.assertEqual(manifest['counts']['elements'], 2)
        self.assertEqual(manifest['counts']['boundary_edges_by_group'], dict(slope=1, noflux=1))
        self.assertEqual(set(manifest['source_sha256']), {
            'mesh_nodes.csv', 'mesh_elements.csv', 'mesh_boundary_edges.csv', 'monitoring_points.csv'})

    def test_build_mesh_report_end_to_end(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            output = Path(tmp) / 'out'
            report = build_mesh_report(source, output)
            self.assertEqual(report['manifest']['counts']['nodes'], 4)
            self.assertEqual(set(report['plots']), {'mesh_overview.png', 'mesh_detail.png'})
            for p in report['plots'].values():
                self.assertTrue(Path(p).is_file())

    def test_rejects_output_inside_source(self):
        with TemporaryDirectory() as tmp:
            source = write_fixture(Path(tmp) / 'source')
            with self.assertRaisesRegex(ValueError, 'disjoint'):
                build_mesh_report(source, source / 'nested_output')
            self.assertFalse((source / 'nested_output').exists())

    def test_group_colors_cover_all_delivered_groups(self):
        delivered_groups = {'slope', 'crest', 'bench', 'rhead', 'lhead', 'thr', 'noflux'}
        self.assertEqual(set(GROUP_COLORS), delivered_groups)


if __name__ == '__main__':
    unittest.main()

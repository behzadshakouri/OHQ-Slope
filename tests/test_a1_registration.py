import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hydrology.a1_registration import register,metadata
from validation.polygon_mesh import preflight

SOURCE='''
raise RuntimeError('supplied code must never execute')
H,XS,XR,gw=6.,4.,10.,9.81
a_vg,n_vg,m_vg,xi=.24*9.81,2.7,.63,.5
Sr,Ss_sat=.25,.92
SENS={'P1':(2,2),'P2':(3,3),'P3':(5,4),'P4':(6,4.5),'P5':(8,5.5)}
def mesh(nx=40,nz=12):
    x=[np.linspace(.2,XS,4),np.linspace(XS,9.8,6)]
    s=np.linspace(0,1,nz+1)
def solve(I,Ks,Ss=.001,yb=(3.9,5.0),T=26):pass
'''


def fixture(path):
    (path/'richards2d.py').write_text(SOURCE);(path/'validate.py').write_text("raise RuntimeError('never execute driver')\n")
    parameters=dict(Ks=.01,Ka=2.,por=.4,psi0=10.,layers=[1.,.5,2.],hp=.1)
    (path/'params_A1.json').write_text(json.dumps(dict(full=parameters,split=dict(parameters,por=.42,psi0=12.))))
    return (hashlib.sha256((path/'richards2d.py').read_bytes()).hexdigest(),hashlib.sha256((path/'validate.py').read_bytes()).hexdigest())


class ExplicitGridTests(unittest.TestCase):
    def test_nonuniform_edges_preserve_exact_polygon_and_probe_ownership(self):
        p=[(0,0),(0,1),(2,1),(2,0)]
        r=preflight(p,3,3,{'inside':(.2,.3)},x_edges=[0,.3,1,2],z_edges=[0,.2,.6,1])
        self.assertEqual(r['active_cells'],9)
        self.assertAlmostEqual(r['partition_area_m2'],2)
        self.assertLess(abs(r['boundary_length_error_m']),1e-9)
        self.assertTrue(r['probes']['inside']['containing_cells'])
        self.assertTrue(all(abs(c['box_fraction']-1)<1e-12 for c in r['cells']))

    def test_invalid_edges_do_not_move_geometry_or_enlarge_budgets(self):
        p=[(0,0),(0,1),(1,1),(1,0)]
        for edges in ([0,.5,.4,1],[.01,.3,.6,1],[0,.5,1],[0,True,.6,1]):
            with self.subTest(edges=edges),self.assertRaises(ValueError):preflight(p,3,3,x_edges=edges)


class RegistrationTests(unittest.TestCase):
    def test_reviewed_synthetic_metadata_is_read_without_executing_source(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp);solver,driver=fixture(source)
            with patch('hydrology.a1_registration.AUDITED_SOLVER_SHA256',solver),patch('hydrology.a1_registration.AUDITED_DRIVER_SHA256',driver):
                r=register(source)
            self.assertTrue(r['source_unchanged'])
            self.assertFalse(r['ready_for_native_forward'])
            self.assertTrue(r['preflight_only'])
            self.assertEqual(set(r['variants']),{'full','split'})
            self.assertFalse(r['observations']['pressure_interpolation_defined'])
            for grid in r['grids']:
                self.assertTrue(grid['mesh']['within_cell_budget'])
                self.assertLess(abs(grid['mesh']['area_closure_error_m2']),1e-10)
                self.assertEqual(set(grid['mesh']['probes']),{'P1','P2','P3','P4','P5'})
                self.assertTrue(all(p['containing_cells'] for p in grid['mesh']['probes'].values()))
                self.assertTrue(all('material_region_id' in c for c in grid['mesh']['cells']))
                self.assertAlmostEqual(grid['geometric_crest_rain_m3_h']+grid['extra_corner_source_m3_h'],grid['source_reference_rain_m3_h'])
                for name,v in r['variants'].items():self.assertAlmostEqual(v['initial_storage_m3'],grid['initial_storage_partition_m3'][name])

    def test_unknown_source_version_is_rejected_instead_of_guessed(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp);fixture(source)
            with self.assertRaisesRegex(ValueError,'Unaudited'):metadata(source)

    def test_unmapped_parameter_is_rejected_and_originals_remain(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp);solver,driver=fixture(source)
            p=source/'params_A1.json';value=json.loads(p.read_text());value['full']['extra_strength_parameter']=1;p.write_text(json.dumps(value))
            before=p.read_bytes()
            with patch('hydrology.a1_registration.AUDITED_SOLVER_SHA256',solver),patch('hydrology.a1_registration.AUDITED_DRIVER_SHA256',driver):
                with self.assertRaisesRegex(ValueError,'Unexpected'):register(source)
            self.assertEqual(p.read_bytes(),before)


if __name__=='__main__':unittest.main()

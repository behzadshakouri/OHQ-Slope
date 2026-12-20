import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hydrology.a1_material import DEFAULT
from hydrology.column import ROOT
from scripts.a1_water_jacobian import render, object_names
from validation.polygon_mesh import preflight


def fixture():
    mesh=preflight([(0,0),(1,0),(1,1),(0,1)],2,2,convex_cells=True)
    for cell in mesh['cells']:cell['material_region_id']=0
    variant=dict(regions=[dict(id=i,z_bounds_m=[i,i+1],native_material=dict(DEFAULT)) for i in range(4)])
    return mesh,variant


class AppliedProfileTests(unittest.TestCase):
    def test_qmake_objects_stop_at_end_of_logical_assignment(self):
        self.assertEqual(object_names('OBJECTS       = a.o \\\n b.o main.o\nDIST = source.cpp\n'),['a.o','b.o','main.o'])
        with self.assertRaises(ValueError):object_names('OBJECTS = a.o source.cpp\n')

    def test_actual_storage_pressure_and_conductivity_laws_preserved(self):
        mesh,variant=fixture()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp);render(path,ROOT/'OpenHydroQual',mesh,variant)
            applied=json.loads((path/'a1_applied_components.json').read_text())
            soil=applied['A1 Applied Soil'];original=json.loads((ROOT/'components/a1_reference_soil.json').read_text())['A1 Reference Soil']
            for name in ('Storage','water_content','pressure_head','head','K_sat','conductivity_x','conductivity_y','specific_storage'):
                self.assertEqual(soil[name],original[name])
            self.assertEqual(soil['layer_multiplier']['expression'],'material_multiplier')
            self.assertEqual(applied['A1 Applied Tensor Flux']['flow']['expression'],'darcy_flux')
            self.assertNotIn('head=10',(path/'a1_applied.ohq').read_text())

    def test_physical_initial_capacity_and_storage_jacobian(self):
        mesh,variant=fixture()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp);render(path,ROOT/'OpenHydroQual',mesh,variant)
            initial=json.loads((path/'initial.json').read_text())
            self.assertEqual(initial['capacity_m2'],[.00025]*4)
            for cell,storage in zip(mesh['cells'],initial['storage_m3']):
                target=.25*(.43*.92+.001*(10-cell['centroid_m'][1]))
                self.assertAlmostEqual(storage,target,places=14)
            rows=(path/'expected.txt').read_text().splitlines();self.assertEqual(rows[0],'4')
            matrix=[list(map(float,s.split())) for s in rows[1:5]]
            self.assertAlmostEqual(matrix[0][0],1920.)
            self.assertAlmostEqual(sum(matrix[0]),0.)

    def test_unreviewed_template_refused(self):
        mesh,variant=fixture()
        with tempfile.TemporaryDirectory() as temp,patch('scripts.a1_water_jacobian.sha256',return_value='changed'):
            with self.assertRaisesRegex(ValueError,'Unreviewed'):render(Path(temp),ROOT/'OpenHydroQual',mesh,variant)


if __name__=='__main__':unittest.main()

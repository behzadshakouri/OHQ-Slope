import json
from pathlib import Path
import tempfile
import unittest
from hydrology.a1_node_cap import specification,render,TEMPLATE,SCALE,TAU
from hydrology.column import ROOT


class NodalCapModelTests(unittest.TestCase):
    def test_normalized_coordinate_rigid_and_physical_links(self):
        c=json.loads(TEMPLATE.read_text());controller=c['A1 Nodal Reaction Controller']
        self.assertEqual(controller['Storage']['rigid'],'true');self.assertEqual(controller['Storage']['unit'],'')
        self.assertEqual(controller['reaction']['expression'],'flux_scale*(Storage-1)')
        self.assertEqual(c['A1 Nodal Reaction Transfer']['flow']['expression'],'reaction.e')
        self.assertEqual(c['A1 Nodal Reaction Closure']['flow']['expression'],'reaction.s+constraint.s')

    def test_activation_and_release_have_independent_known_mass_reference(self):
        a=specification('activation');r=specification('release')
        self.assertGreater(a['cap'],a['initial']);self.assertGreater(a['rain'],0.)
        self.assertEqual(r['cap'],r['initial']);self.assertLess(r['rain'],0.)
        self.assertEqual(a['initial_coordinate'],1.);self.assertEqual(specification('activation',True)['initial_coordinate'],2.)

    def test_rigid_spatial_jacobian_branches_and_head_reference(self):
        for active in (False,True):
            with tempfile.TemporaryDirectory() as temp:
                folder=Path(temp);render(folder,ROOT/'OpenHydroQual','activation',50,active_initial=active);rows=(folder/'expected.txt').read_text().splitlines();matrix=[list(map(float,row.split())) for row in rows[1:5]]
                self.assertEqual(matrix[0][1],SCALE)
                self.assertEqual(matrix[1][0],-1/TAU if active else 0.)
                self.assertEqual(matrix[1][1],0. if active else SCALE)
                self.assertEqual(len(rows[-1].split()),4)


if __name__=='__main__':unittest.main()

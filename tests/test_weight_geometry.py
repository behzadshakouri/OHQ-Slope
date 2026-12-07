import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_bishop_archive_replay as fixture
from validation.geostudio_weight_geometry import polygon_area,decompose


class WeightGeometryTests(unittest.TestCase):
    def test_polygon_area_known_trapezoid_and_reject_negative(self):
        row={'ColumnWidth':2,'YBackTopLeft':2,'YBackTopRight':1,'YBackBotLeft':.5,'YBackBotRight':.5}
        self.assertEqual(polygon_area(row),2.)
        with self.assertRaises(ValueError):polygon_area({**row,'YBackBotLeft':5})

    @patch('validation.geostudio_weight_geometry.sample_at_probe')
    @patch('validation.geostudio_weight_geometry.SavedPressureField')
    def test_matched_weight_zero_effect_and_ordered_effects_telescope(self,field,sample):
        field.return_value.pressure_history.return_value=[{'time_h':t,'pressure_kpa':0.} for t in (0.,1/12)]
        sample.return_value=[{'time_h':t,'pressure_head_m':0.} for t in (0.,1/12)]
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);a=d/'a.gsz';fixture.ArchiveReplayTests().fixture(a)
            with ZipFile(a) as z:items=[(n,z.read(n)) for n in z.namelist()]
            with ZipFile(a,'w') as z:
                for n,data in items:
                    if n.endswith('/column_1.csv'):
                        lines=data.decode().splitlines();lines[0]+=',X,Y,YBackTopLeft,YBackTopRight,YBackBotLeft,YBackBotRight';lines[1]+=',0.5,0.5,2,2,0.5,0.5';data=('\n'.join(lines)+'\n').encode()
                    z.writestr(n,data)
            native=d/'native.json';native.write_text('{"state":"completed","balance_and_ledger_passed":true,"native":{}}')
            g=d/'geometry.json';spec={'ground':[[0,2],[2,1]],'entry_x_m':0.,'exit_x_m':2.,'sagitta_m':.25,'slices':2,'unit_weight_kn_m3':10.,'cohesion_kpa':4.}
            g.write_text(json.dumps(spec));result=decompose(a,native,g,'Test')
            for r in result['history']:
                for v in r['sources'].values():
                    self.assertAlmostEqual(v['weight_effect'],0.)
                    self.assertAlmostEqual(v['weight_effect']+v['discretization_effect'],v['total_effect'])
            g.write_text(json.dumps({**spec,'unit_weight_kn_m3':12.}));changed=decompose(a,native,g,'Test')
            self.assertLess(changed['history'][0]['sources']['parent']['weight_effect'],0.)
            self.assertFalse(changed['field_validated'])


if __name__=='__main__':unittest.main()

import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_bishop_archive_replay as archive_fixture
from validation.geostudio_slice_transfer import transfer


class SlicePressureTransferTests(unittest.TestCase):
    def fixture(self,folder):
        archive=folder/'case.gsz';archive_fixture.ArchiveReplayTests().fixture(archive)
        with ZipFile(archive) as z:items=[(n,z.read(n)) for n in z.namelist()]
        with ZipFile(archive,'w') as z:
            for n,data in items:
                if n.endswith('/column_1.csv'):
                    lines=data.decode().splitlines();lines[0]+=',X,Y';lines[1]+=',0.5,0.5';data=('\n'.join(lines)+'\n').encode()
                z.writestr(n,data)
        native=folder/'native.json';native.write_text(json.dumps({'state':'completed','balance_and_ledger_passed':True,'native':{}}))
        return archive,native

    @patch('validation.geostudio_slice_transfer.sample_at_probe')
    @patch('validation.geostudio_slice_transfer.SavedPressureField')
    def test_pressure_only_control_known_single_slice_solution(self,field,sample):
        field.return_value.pressure_history.return_value=[{'time_h':t,'pressure_kpa':0.} for t in (0.,1/12)]
        sample.return_value=[{'time_h':t,'pressure_head_m':.2} for t in (0.,1/12)]
        with tempfile.TemporaryDirectory() as d:
            a,n=self.fixture(Path(d));r=transfer(a,[n],'Test')
        angle=math.radians(25);phi=math.radians(30);u=.2*9.807
        expected=(2*4+(30*math.cos(angle)**2-2*u)*math.tan(phi))/(30*math.sin(angle)*math.cos(angle))
        for row in r['history']:
            self.assertAlmostEqual(row['sources']['parent_mesh']['fs'],row['native_slice_replay_fs'])
            native=next(v for k,v in row['sources'].items() if k!='parent_mesh')
            self.assertAlmostEqual(native['fs'],expected)
            self.assertLess(native['fs_minus_native_slice_replay'],0.)
        self.assertEqual(len(r['slice_pressures']),4)

    @patch('validation.geostudio_slice_transfer.SavedPressureField')
    def test_incomplete_native_input_and_time_mismatch_rejected(self,field):
        with tempfile.TemporaryDirectory() as d:
            a,n=self.fixture(Path(d));n.write_text('{"state":"failed"}')
            with self.assertRaisesRegex(ValueError,'completed'):transfer(a,[n],'Test')
            n.write_text('{"state":"completed","balance_and_ledger_passed":true,"native":{}}')
            field.return_value.pressure_history.return_value=[{'time_h':0.,'pressure_kpa':0.}]
            with patch('validation.geostudio_slice_transfer.sample_at_probe',return_value=[{'time_h':0.,'pressure_head_m':0.}]):
                with self.assertRaisesRegex(ValueError,'matching saved times'):transfer(a,[n],'Test')


if __name__=='__main__':unittest.main()

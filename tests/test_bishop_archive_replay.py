import csv
import io
import math
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from validation.geostudio_bishop_replay import replay


class ArchiveReplayTests(unittest.TestCase):
    def fixture(self,path,fs=None,load=0.,method='Bishop',suction=0.):
        angle=math.radians(25);phi=math.radians(30);b=2.;w=30.;cohesion=4.
        exact=(b*cohesion+w*math.cos(angle)**2*math.tan(phi))/(w*math.sin(angle)*math.cos(angle))
        keys=['ColumnNum','ColumnWidth','ColumnWeight','BotAlphaX','CohesiveStrength','PoreWaterPressure',
              'SuctionStrength','ResistingMomentX','ActivatingMomentX','AirPressure','SeismicForceX','SeismicForceY',
              'SurchargeForceX','SurchargeForceY','PointForceX','PointForceY','ReinforcementForceX','ReinforcementForceY',
              'ReinforcementShearForceX','ReinforcementShearForceY']
        row=dict.fromkeys(keys,0.);row.update(ColumnNum=1,ColumnWidth=b,ColumnWeight=w,BotAlphaX=-angle,
            CohesiveStrength=cohesion,ResistingMomentX=exact,ActivatingMomentX=1.,SurchargeForceY=load,SuctionStrength=suction)
        stream=io.StringIO();writer=csv.DictWriter(stream,keys);writer.writeheader();writer.writerow(row)
        xml=f'<Root><Analysis><Name>Test</Name><Method>{method}</Method><TimeIncrements><TimeSteps><TimeStep ElapsedTime="300" Save="true"/></TimeSteps></TimeIncrements></Analysis><PhiPrime>30</PhiPrime><UnsatPhiB>10</UnsatPhiB></Root>'
        with ZipFile(path,'w') as z:
            z.writestr('Test/snapshot.xml',xml)
            for i in (0,1):
                z.writestr(f'Test/{i:03d}/slip_surface.csv',f'SlipNum,SlipFOS\n1,{exact if fs is None else fs}\n')
                z.writestr(f'Test/{i:03d}/column_1.csv',stream.getvalue())
        return exact

    def test_known_equilibrium_saved_times_and_roundoff(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.gsz';expected=self.fixture(p,load=1e-16);result=replay(p,'Test')
        self.assertEqual([r['time_h'] for r in result['history']],[0.,1/12])
        self.assertAlmostEqual(result['history'][0]['replayed_fs'],expected)
        self.assertLess(result['maximum_absolute_fs_difference'],1e-12)
        self.assertFalse(result['field_validated'])

    def test_reject_failed_solver_external_load_wrong_method_and_suction(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.gsz'
            for change in ({'fs':999},{'load':1.},{'method':'MorgensternPrice'},{'suction':2.}):
                self.fixture(p,**change)
                with self.assertRaises(ValueError):replay(p,'Test')


if __name__=='__main__':unittest.main()

import math
from pathlib import Path
import tempfile
import unittest
from hydrology.a1_material import DEFAULT,reference
from hydrology.a1_nodal_registration import register
from hydrology.a1_source_forced import control,ForcedReference,render
from hydrology.column import ROOT


def fixture():
    variant=dict(crest_pressure_cap_m=.4,initial_pressure_head_m=-1.8,regions=[dict(native_material=dict(DEFAULT)) for _ in range(4)])
    case=dict(schema='ohq-slope.a1-registration.v1',source_metadata=dict(H=5.7,XS=7.,XR=16.9,x_min=.4,x_max=16.6,yb=[3.9,5.],SENS=dict(P4=[8.35,4.65]),gw=9.81),unit_width_m=1.,rainfall=dict(intensity_m_day=.72),variants=dict(full=variant),observations=dict(available_source_pressure_sensors=['P4']))
    return register(case,8,4,'full'),variant


class SourceForcedTests(unittest.TestCase):
    def test_reference_uses_source_initial_state_and_closes_forced_water_rate(self):
        r,v=fixture();initial,duration=control(r,v);ref=ForcedReference.__new__(ForcedReference);ref.registration=r;ref.geometry=r['geometry'];ref.variant=v
        self.assertGreater(duration,0.)
        self.assertAlmostEqual(math.fsum(ref.rate(initial['storage_m3'])),math.fsum(r['rain_total_m3_day']),places=12)
        self.assertTrue(all(p==-1.8 for p in initial['pressure_m']))
        for x,volume in zip(initial['storage_m3'],r['geometry']['lumped_volume_m3']):self.assertAlmostEqual(x/volume,reference(-1.8,DEFAULT)['water_content'])

    def test_applied_model_adds_physical_loads_and_separately_named_spatial_payload(self):
        r,v=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);model,initial,duration,declared=render(folder,ROOT/'OpenHydroQual',r,v,50);text=model.read_text()
            self.assertEqual(text.count('create block;type=A1 Nodal Reaction Controller'),len(r['pressure_caps']))
            self.assertTrue((folder/'uncoupled_spatial_expected.txt').is_file());self.assertFalse((folder/'expected.txt').exists())
            self.assertEqual(declared['Rain_water'],10.);self.assertEqual(declared['Collector_water'],10.)
            self.assertTrue(all(declared[f'reaction_{i}']==0 for i in r['pressure_caps']))


if __name__=='__main__':unittest.main()

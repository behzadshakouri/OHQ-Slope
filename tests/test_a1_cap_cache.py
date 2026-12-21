from pathlib import Path
import tempfile
import unittest
from validation.a1_cap_cache import load_cache
from validation.reference_history import sha256


class CapCacheTests(unittest.TestCase):
    def test_exact_hash_cache_is_checked_against_current_forcing(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'reference.npz';np.savez_compressed(p,time_coarse_days=np.arange(2049)/2048,head_increment_coarse_m=np.zeros((2049,2)),reaction_coarse_m3_day=np.zeros((2049,2)))
            assembled=dict(stiffness_m2_day=[[1.,-1.],[-1.,1.]],capacity_m2=[1.,1.]);args=(p,sha256(p),assembled,[0.,0.],{0:1.},[0.,0.],1.,2048);ref,review=load_cache(*args)
            self.assertTrue(review['passed']);self.assertEqual(ref.KKT,0.);self.assertFalse(review['reference_rerun'])
            with self.assertRaises(ValueError):load_cache(p,sha256(p),assembled,[.1,0.],{0:1.},[0.,0.],1.,2048)
            with self.assertRaises(ValueError):load_cache(p,'incorrect',*args[2:])


if __name__=='__main__':unittest.main()

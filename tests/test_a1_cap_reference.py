import unittest
from hydrology.a1_cap_reference import quadratic_step


class CapQPTests(unittest.TestCase):
    def test_coupled_bound_and_exact_reaction(self):
        x,e,active,review=quadratic_step([[2.,-1.],[-1.,2.]],[3.,0.],[0.,0.],{0:1.})
        self.assertAlmostEqual(x[0],1.);self.assertAlmostEqual(x[1],.5);self.assertAlmostEqual(e[0],1.5);self.assertAlmostEqual(e[1],0.)
        self.assertEqual(active,{0});self.assertLess(review['KKT'],1e-12)

    def test_active_release_and_nonmonotone_SPD_operator(self):
        x,e,active,review=quadratic_step([[2.,1.],[1.,2.]],[-1.,0.],[0.,0.],{0:0.},{0})
        self.assertAlmostEqual(x[0],-2/3);self.assertAlmostEqual(x[1],1/3);self.assertEqual(active,set());self.assertEqual(list(e),[0.,0.])
        with self.assertRaises(ValueError):quadratic_step([[1.,2.],[2.,1.]],[0.,0.],[0.,0.],{})


if __name__=='__main__':unittest.main()

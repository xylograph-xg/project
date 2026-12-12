"""Independent forward-model attacks using exact channel probabilities."""
from fractions import Fraction as F
from itertools import product
import unittest

from orientation_identifiability import orientation_signs


def observe(total, collected, dark):
    radiative = total-dark
    optical = collected/radiative
    return 1/total, radiative/total*optical, optical


class OrientationTests(unittest.TestCase):
    def test_identical_curves_opposite_trends_and_flat_boundary(self):
        hs = [F(i,8) for i in range(9)]
        observations = []
        for dark, trend in [(0,1),(F(4,7),0),(F(3,2),-1)]:
            curves = [observe(2+2*h, F(1,2)+F(7,10)*h, dark) for h in hs]
            observations.append([c[:2] for c in curves])
            for left,right in zip(curves,curves[1:]):
                self.assertEqual((right[2]>left[2])-(right[2]<left[2]),trend)
        self.assertEqual(observations[0],observations[1])
        self.assertEqual(observations[0],observations[2])

    def test_forward_grid_including_saturated_and_equal_endpoints(self):
        grid = [(F(r), F(s,2)) for r in range(1,5) for s in range(1,2*r+1)]
        for (r0,s0),(r1,s1) in product(grid,repeat=2):
            upper,n0,n1 = map(F,orientation_signs((r0,r1),(s0,s1)))
            for weight in [F(0),F(1,2),F(1)]:
                b = upper*weight
                _,_,left = observe(r0,s0,b)
                _,_,right = observe(r1,s1,b)
                self.assertTrue(0 < min(left,right) <= max(left,right) <= 1)
                self.assertEqual((right-left)*(r0-b)*(r1-b), (1-weight)*n0+weight*n1)
            self.assertTrue(any(r-upper-F(1,100)<s for r,s in ((r0,s0),(r1,s1))))

    def test_nonaffine_collection_defeats_endpoint_inference(self):
        # A smooth interior bump leaves both endpoints unchanged and all rates physical.
        def optical(h):
            return observe(F(2), 1+h*(1-h), F(0))[2]
        self.assertEqual(optical(F(0)),optical(F(1)))
        self.assertGreater(optical(F(1,2)),optical(F(0)))


if __name__ == "__main__":
    unittest.main()

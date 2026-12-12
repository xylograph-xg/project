from fractions import Fraction as F
import unittest

from orientation_calibration import compare_designs, endpoint_bounds
from orientation_pilot import audit, lifetime_bounds


class CalibrationTests(unittest.TestCase):
    def test_drift_threshold_and_attainment(self):
        for drift, expected in [("0",[1]),("1/10",[0,1]),("1/5",[-1,0,1])]:
            result = endpoint_bounds((2,4),("1/2","6/5"),0,("3/4","3/4"),drift)
            self.assertEqual(result["signs"],expected)
            for score,(b0,bh,b1) in (result["minimum"],result["maximum"]):
                self.assertEqual(b0,bh)
                self.assertLessEqual(abs(b0-b1),F(drift))
                self.assertEqual(score,(F(6,5)/(4-b1)-F(1,2)/(2-b0))*(2-b0)*(4-b1))

    def test_incompatible_and_touching_measurements(self):
        self.assertFalse(endpoint_bounds((2,4),("1/2","6/5"),0,(0,0))["feasible"])
        result = compare_designs((2,4),("1/2","6/5"),(0,1),
                                 [(0,"1/8",2),(1,"1/8",1)])
        self.assertEqual(result["cheapest"]["h"],0)
        self.assertFalse(result["candidates"][1]["separated"])

    def test_mixture_bound_attained(self):
        lower,upper = lifetime_bounds(1,3,2)
        self.assertEqual(lower,F(1,2))
        self.assertEqual(upper,(F(1,1)+F(1,3))/2)
        self.assertEqual(lifetime_bounds(2,2,2),(lower,lower))

    def test_hidden_truth_coverage(self):
        result = audit(seed=87,count=12)
        self.assertEqual(result["truth_covered"],12)

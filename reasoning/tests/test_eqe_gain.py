from fractions import Fraction as F
import unittest
from eqe_gain import branches, exact_source


class EQEGain(unittest.TestCase):
    def test_same_measured_gain_three_directions(self):
        a,b=F(1,10),F(1,5)
        result=branches(a,b,F(1),F(3))
        self.assertEqual(result["tight_gain_interval"],["2/3","2"])
        for sign,case in result["branches"].items():
            o1,o2=map(F,case["outcoupling"])
            i1,i2=map(F,case["internal_efficiency"])
            self.assertEqual((i1*o1,i2*o2),(a,b))
            self.assertEqual((i2>i1)-(i2<i1),{"increase":1,"equal":0,"decrease":-1}[sign])

    def test_touching_threshold_caps_and_empty(self):
        a,b=F(1,10),F(1,5)
        result=branches(a,b,F(2),F(20))
        self.assertEqual(result["tight_gain_interval"],["1/5","1"])
        self.assertFalse(result["branches"]["increase"]["feasible"])
        self.assertTrue(result["branches"]["equal"]["feasible"])
        self.assertFalse(branches(a,b,F(11),F(20))["feasible"])

    def test_exact_source_requires_unique_pinned_record(self):
        card = dict(record="b", latex_sha256="tex", premises={"eqe":"pin"})
        source = dict(record="b", latex_sha256="tex", signatures=[{"fingerprint":"pin"}])
        other = dict(source, record="a")
        self.assertEqual(exact_source({"lexical_hits":[other, source]}, card), source)
        for hits in ([other], [source, source], [dict(source, latex_sha256="changed")],
                     [dict(source, signatures=[])]):
            with self.assertRaises(ValueError):
                exact_source({"lexical_hits":hits}, card)

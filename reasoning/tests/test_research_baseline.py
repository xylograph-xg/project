"""Data-independent scientific regressions in the active numerical environment."""
import unittest

import numpy as np

from donor_window.distance_scale import verify
from quenching_study.continuum_bounds import Stack
from theory_lab import triplet_identifiability as triplet
from transport_inference.rational_checks import evaluate


class ResearchBaseline(unittest.TestCase):
    def test_donor_equal_two_gates_separated_third(self):
        result = verify()
        self.assertEqual(result["sharp_weight"], "91/155")
        self.assertEqual(result["mixed_D"][:2], result["single_D"][:2])
        self.assertEqual(result["mixed_D"][2], "173/481")
        self.assertEqual(result["single_D"][2], "91/263")

    def test_transport_sharp_four_state_chain(self):
        chain = [[0, 1, 0, 0], [1, 0, 1, 0], [0, 1, 0, 1], [0, 0, 1, 0]]
        result, _, _ = evaluate(chain, [1, 2, 2, 1])
        self.assertEqual((result["mean"], result["cv2"], result["best"]), ("18", "19/54", "19/54"))

    def test_transport_mass_away_from_optimum(self):
        from fractions import Fraction

        chain = [[0, 1, 0], [1, 0, 1], [0, 1, 0]]
        result, _, _ = evaluate(chain, [1, 1, 1])
        self.assertEqual(result["optimum"], ["1/4", "1/2", "1/4"])
        self.assertGreater(Fraction(result["cv2"]), Fraction(result["best"]))

    def test_triplet_distinct_rates_identical_light(self):
        result = triplet.degeneracy()
        self.assertNotEqual(*result["rates"])
        self.assertLess(result["PL_all_three_initial_states_max_difference"], 1e-12)

    def test_triplet_recovery_with_independent_gates(self):
        matrix = triplet.generator(triplet.BASE)
        ratios = triplet.emission_ratios(matrix, triplet.GATES)
        np.testing.assert_allclose(triplet.recover(triplet.GATES, ratios), triplet.BASE, rtol=1e-11)

    def test_quenching_uniform_sink_exact_solution(self):
        # Unit source, reflecting boundaries and uniform loss k=2 give n(z)=1/2.
        stack = Stack(np.full(6, 2.0))
        field = stack.solution(np.ones((6, 1)))
        np.testing.assert_allclose(field[0], 0.5, rtol=0, atol=1e-12)
        self.assertAlmostEqual(stack.product(field, field)[0, 0], 0.25, places=12)

    def test_quenching_nonuniform_sink_conserves_total_source(self):
        rates = np.array([0.5, 2., 4., 1.])
        sources = np.array([[1., 0.], [0., 0.], [0., 2.], [0., 1.]])
        stack = Stack(rates)
        integrals = stack.cell_integrals(stack.solution(sources))
        np.testing.assert_allclose(rates @ integrals, sources.mean(axis=0), rtol=1e-12)

"""Analyse de sensibilite des poids : proprietes mathematiques + integration a l'opportunite."""
from odoo.tests.common import BaseCase

from ..tools import sensitivity
from .common import EcoCase

W = {"material": 0.315, "quantity": 0.225, "distance": 0.135, "date": 0.09, "eco": 0.135, "precedent": 0.10}


class TestSensitivityTools(BaseCase):
    def test_zero_perturbation_leaves_decision_unchanged(self):
        scores = {"material": 0.8, "quantity": 0.7, "distance": 0.6, "date": 1.0, "eco": 0.5, "precedent": 0.4}
        res = sensitivity.pair_robustness(scores, W, 0.30, rel=0.0, n=50)
        self.assertEqual(res["stable_share"], 1.0)
        self.assertAlmostEqual(res["low"], res["high"])

    def test_far_from_threshold_is_fully_stable(self):
        scores = dict.fromkeys(W, 0.95)
        self.assertEqual(sensitivity.pair_robustness(scores, W, 0.30)["stable_share"], 1.0)

    def test_on_the_threshold_is_fragile(self):
        scores = {"material": 0.9, "quantity": 0.1, "distance": 0.5, "date": 0.5, "eco": 0.5, "precedent": 0.5}
        nominal = sensitivity.pair_robustness(scores, W, 0.0)["nominal"]
        res = sensitivity.pair_robustness(scores, W, nominal)
        self.assertLess(res["stable_share"], 0.9)

    def test_reproducible_with_same_seed(self):
        scores = {"material": 0.9, "quantity": 0.1, "distance": 0.5, "date": 0.5, "eco": 0.5, "precedent": None}
        a = sensitivity.pair_robustness(scores, W, 0.45, seed=7)
        b = sensitivity.pair_robustness(scores, W, 0.45, seed=7)
        self.assertEqual(a, b)

    def test_range_contains_nominal(self):
        scores = {"material": 0.9, "quantity": 0.1, "distance": 0.5, "date": 0.5, "eco": 0.5, "precedent": 0.2}
        res = sensitivity.pair_robustness(scores, W, 0.3, n=400)
        self.assertLessEqual(res["low"], res["nominal"] + 1e-9)
        self.assertGreaterEqual(res["high"], res["nominal"] - 1e-9)

    def test_global_study_is_small_and_reproducible(self):
        a = sensitivity.global_study(W, 0.30, n_pairs=500, n_draws=4)
        b = sensitivity.global_study(W, 0.30, n_pairs=500, n_draws=4)
        self.assertEqual(a, b)
        self.assertLess(a["decision_change_rate"], 0.10)
        self.assertEqual(set(a["one_at_a_time"]), set(W))


class TestMatchRobustness(EcoCase):
    def test_opportunity_exposes_its_robustness(self):
        self.surplus(), self.need()
        self.run_engine()
        match = self.Match.search([])
        self.assertTrue(0.0 <= match.robustness_share <= 1.0)
        self.assertLessEqual(match.robustness_low, match.final_score + 1e-9)
        self.assertGreaterEqual(match.robustness_high, match.final_score - 1e-9)

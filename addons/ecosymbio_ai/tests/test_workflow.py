from odoo.exceptions import UserError

from .common import EcoCase


class TestWorkflow(EcoCase):
    def setUp(self):
        super().setUp()
        self.s, self.n = self.surplus(), self.need()
        self.run_engine()
        self.match = self.Match.search([])

    def test_disclosure_levels_follow_the_agreement(self):
        self.assertEqual(self.match.disclosure_level, "0")
        self.match.action_manager_set("supplier", "interested")
        self.assertEqual((self.match.state, self.match.disclosure_level), ("interested", "1"))
        self.match.action_manager_set("receiver", "accepted")
        self.assertEqual(self.match.disclosure_level, "1")
        self.match.action_manager_set("supplier", "accepted")
        self.assertEqual((self.match.state, self.match.disclosure_level), ("agreed", "2"))

    def test_agreement_creates_one_transaction_with_impact(self):
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        trx = self.match.transaction_ids
        self.assertEqual(len(trx), 1)
        self.assertAlmostEqual(trx.quantity_kg, 400.0)
        self.assertEqual(trx.state, "planned")
        self.assertEqual(trx.waste_avoided_kg, 0.0, "rien n'est evite tant que l'echange n'a pas eu lieu")
        self.assertAlmostEqual(trx.co2_typical, self.match.co2_typical)
        trx.action_done()
        self.assertEqual((trx.state, trx.waste_avoided_kg), ("done", 400.0))

    def test_refusal_closes_the_opportunity_and_cancels_the_plan(self):
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        self.match.action_manager_set("receiver", "refused")
        self.assertEqual(self.match.state, "refused")
        self.assertEqual(self.match.transaction_ids.state, "cancelled")
        with self.assertRaises(UserError):
            self.match.action_manager_set("supplier", "accepted")

    def test_refusal_is_not_possible_after_completion(self):
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        self.match.transaction_ids.action_done()
        with self.assertRaises(UserError):
            self.match.action_manager_set("receiver", "refused")

    def test_disclosure_cap_is_respected(self):
        self.s.max_disclosure = "1"
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        self.assertEqual(self.match.state, "agreed")
        self.assertEqual(self.match.disclosure_level, "1", "l'offreur n'accepte pas de reveler son identite")

    def test_committed_quantity_is_not_reallocated(self):
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        other = self.need(partner=self.c, qty=300, max_distance_km=900)
        self.run_engine()
        extra = self.Match.search([("need_id", "=", other.id)])
        self.assertAlmostEqual(extra.quantity_kg, 100.0)
        # Seule la part engagee (accord) est retiree de la disponibilite ; une proposition ne reserve rien.
        self.assertAlmostEqual(self.s.available_kg, 100.0)
        self.assertEqual(extra.state, "proposed")

    def test_unknown_decision_is_rejected(self):
        with self.assertRaises(UserError):
            self.match.sudo().action_respond("maybe")

    def test_transitions_are_ordered(self):
        self.match.action_manager_set("supplier", "accepted")
        with self.assertRaises(UserError):
            self.match.action_manager_set("supplier", "interested")

"""Tests de securite : trois entreprises A (TextilePro), B (GreenBuild) et C (MetalSud)."""
import json

from odoo.exceptions import AccessError
from odoo.service.model import get_public_method

from .common import EcoCase


class TestSecurity(EcoCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ua = cls.portal_user(cls.a, "a@test.eco")
        cls.ub = cls.portal_user(cls.b, "b@test.eco")
        cls.uc = cls.portal_user(cls.c, "c@test.eco")

    def setUp(self):
        super().setUp()
        self.sa = self.surplus(partner=self.a)
        self.nb = self.need(partner=self.b)
        self.run_engine()
        self.match = self.Match.search([])

    # --- annonces ---------------------------------------------------------
    def test_a_reads_no_announcement_of_b(self):
        self.assertEqual(self.Need.with_user(self.ua).search([]), self.Need)
        self.assertEqual(self.Surplus.with_user(self.ua).search([]), self.sa)
        with self.assertRaises(AccessError):
            self.nb.with_user(self.ua).read(["quantity"])

    def test_c_sees_nothing_of_the_exchange(self):
        for model in (self.Surplus, self.Need, self.Match):
            self.assertFalse(model.with_user(self.uc).search([]))

    def test_portal_cannot_create_announcement_for_another_company(self):
        with self.assertRaises(AccessError):
            self.Surplus.with_user(self.ub).create({
                "partner_id": self.a.id, "material_id": self.m_cotton.id, "quantity": 10})

    def test_portal_can_create_own_announcement(self):
        rec = self.Surplus.with_user(self.ub).create({
            "partner_id": self.b.id, "material_id": self.m_cotton.id, "quantity": 10})
        self.assertEqual(rec.partner_id, self.b)

    def test_portal_cannot_delete_announcements(self):
        with self.assertRaises(AccessError):
            self.sa.with_user(self.ua).unlink()

    # --- divulgation progressive -----------------------------------------
    def _dump(self, user):
        rows = self.Match.with_user(user).search_read(
            [], ["counterpart_label", "counterpart_name", "final_score", "quantity_kg", "explanation",
                 "distance_band", "state", "my_side", "my_state", "their_state"])
        return rows, json.dumps(rows, default=str, ensure_ascii=False)

    def test_level_0_hides_identity(self):
        rows, blob = self._dump(self.ua)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("GreenBuild", blob)
        self.assertNotIn("Sousse", blob)
        self.assertFalse(rows[0]["counterpart_name"])
        self.assertIn("anonyme", rows[0]["counterpart_label"])
        _, blob_b = self._dump(self.ub)
        self.assertNotIn("TextilePro", blob_b)
        self.assertNotIn("Monastir", blob_b)

    def test_level_1_reveals_profile_only(self):
        self.match.action_manager_set("supplier", "interested")
        rows, blob = self._dump(self.ub)
        self.assertIn("Monastir", blob)
        self.assertNotIn("TextilePro", blob)
        rows_a, blob_a = self._dump(self.ua)
        self.assertIn("Sousse", blob_a)
        self.assertIn("vérifiée", blob_a)
        self.assertNotIn("GreenBuild", blob_a)

    def test_level_2_reveals_identity_to_both_parties_only(self):
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        self.assertEqual(self._dump(self.ua)[0][0]["counterpart_name"], "GreenBuild")
        self.assertEqual(self._dump(self.ub)[0][0]["counterpart_name"], "TextilePro")
        self.assertEqual(self._dump(self.uc)[0], [])

    def test_identity_fields_are_forbidden_to_portal(self):
        match = self.match.with_user(self.ua)
        for field in ("supplier_id", "receiver_id", "surplus_id", "need_id", "distance_km", "supplier_state"):
            with self.assertRaises(AccessError, msg=field):
                match.read([field])

    # --- ecriture et methodes ---------------------------------------------
    def test_portal_answers_through_the_controlled_method(self):
        self.match.with_user(self.ua).action_respond("interested")
        self.assertEqual(self.match.supplier_state, "interested")
        self.assertEqual(self.match.receiver_state, "pending")
        self.assertEqual(self.match.state, "interested")

    def test_unrelated_company_cannot_answer(self):
        with self.assertRaises(AccessError):
            self.match.with_user(self.uc).action_respond("accepted")

    def test_portal_cannot_write_status_directly(self):
        with self.assertRaises(AccessError):
            self.match.with_user(self.ua).write({"state": "agreed"})
        with self.assertRaises(AccessError):
            self.match.with_user(self.ua).write({"supplier_state": "accepted"})

    def test_portal_cannot_answer_for_the_other_party(self):
        self.match.with_user(self.ua).action_respond("accepted")
        self.assertEqual(self.match.receiver_state, "pending")

    def test_portal_cannot_run_the_engine_or_act_as_manager(self):
        with self.assertRaises(AccessError):
            self.Run.with_user(self.ua).action_run_engine()
        with self.assertRaises(AccessError):
            self.match.with_user(self.ua).action_manager_set("supplier", "accepted")
        with self.assertRaises(AccessError):
            self.env["ecosymbio.demo"].with_user(self.ua).action_load_demo()

    def test_computation_methods_are_not_callable_remotely(self):
        for model, name in (("ecosymbio.match.run", "_run_engine"), ("ecosymbio.match.run", "_evaluate_pair"),
                            ("ecosymbio.impact", "_estimate"), ("ecosymbio.match", "_set_party_state"),
                            ("ecosymbio.demo", "_load_demo")):
            with self.assertRaises(AccessError, msg=name):
                get_public_method(self.env[model], name)

    def test_portal_cannot_read_reference_rules(self):
        for model in ("ecosymbio.emission.factor", "ecosymbio.engine.config", "ecosymbio.material.compatibility",
                      "ecosymbio.match.run"):
            with self.assertRaises(AccessError, msg=model):
                self.env[model].with_user(self.ua).search([])

    def test_portal_reads_catalogue_but_cannot_edit_it(self):
        self.assertTrue(self.env["ecosymbio.material"].with_user(self.ua).search([]))
        with self.assertRaises(AccessError):
            self.m_cotton.with_user(self.ua).write({"name": "Hack"})

    def test_transactions_visible_only_to_their_parties(self):
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        T = self.env["ecosymbio.transaction"]
        self.assertEqual(len(T.with_user(self.ua).search([])), 1)
        self.assertEqual(len(T.with_user(self.ub).search([])), 1)
        self.assertFalse(T.with_user(self.uc).search([]))
        with self.assertRaises(AccessError):
            T.with_user(self.ua).search([]).write({"state": "done"})

    # --- groupes internes -------------------------------------------------
    def test_internal_user_group_is_read_only_on_operations(self):
        user = self.env["res.users"].create({
            "name": "Viewer", "login": "viewer@test.eco",
            "groups_id": [(6, 0, [self.env.ref("ecosymbio_ai.group_ecosymbio_user").id])],
        })
        self.assertTrue(self.Match.with_user(user).search([]))
        with self.assertRaises(AccessError):
            self.match.with_user(user).write({"final_score": 0.0})
        with self.assertRaises(AccessError):
            self.Run.with_user(user).action_run_engine()

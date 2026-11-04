from odoo.tests.common import TransactionCase


class TestDemo(TransactionCase):
    def test_demo_dataset_is_idempotent_and_coherent(self):
        demo = self.env["ecosymbio.demo"].with_context(tracking_disable=True)
        demo._load_demo(with_users=True)
        Match = self.env["ecosymbio.match"]
        n_matches = Match.search_count([])
        n_partners = self.env["res.partner"].search_count([("ecosymbio_member", "=", True)])
        self.assertGreaterEqual(n_matches, 3)
        demo._load_demo(with_users=True)
        self.assertEqual(Match.search_count([]), n_matches)
        self.assertEqual(self.env["res.partner"].search_count([("ecosymbio_member", "=", True)]), n_partners)
        # Le scenario de reference : TextilePro -> GreenBuild
        ref = Match.search([("supplier_id.name", "=", "TextilePro"), ("receiver_id.name", "=", "GreenBuild")])
        self.assertEqual(len(ref), 1)
        self.assertAlmostEqual(ref.quantity_kg, 400.0)
        # L'acier et le PET ne se rencontrent pas
        self.assertFalse(Match.search([("supplier_id.name", "=", "MetalSud"), ("state", "!=", "expired")]))

    def test_admin_sees_the_demo_and_engine_menus(self):
        """Regression : un menu pointant vers un modele sans droits d'acces est cache, meme a l'administrateur."""
        admin = self.env.ref("base.user_admin")
        visible = self.env["ir.ui.menu"].with_user(admin)._visible_menu_ids()
        for xmlid in ("menu_ecosymbio_load_demo", "menu_ecosymbio_run_now", "menu_ecosymbio_factors"):
            self.assertIn(self.env.ref("ecosymbio_ai." + xmlid).id, visible, xmlid)

    def test_demo_action_runs_for_admin(self):
        admin = self.env.ref("base.user_admin")
        action = self.env.ref("ecosymbio_ai.action_load_demo_server").with_user(admin).with_context(
            tracking_disable=True)
        result = action.run()
        self.assertEqual(result["tag"], "display_notification")
        self.assertTrue(self.env["ecosymbio.match"].search_count([]))

    def test_demo_reload_restores_reference_announcements(self):
        demo = self.env["ecosymbio.demo"].with_context(tracking_disable=True)
        demo._load_demo()
        need = self.env["ecosymbio.need"].search([("note", "=", "demo-6")])
        owner = need.partner_id
        need.partner_id = self.env["res.partner"].search([("name", "=", "BoisCap")], limit=1)
        demo._load_demo()
        self.assertEqual(need.partner_id, owner)
        self.assertEqual(owner.name, "ElevageCap")

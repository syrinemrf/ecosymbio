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

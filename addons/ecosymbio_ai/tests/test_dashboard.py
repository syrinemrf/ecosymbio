from .common import EcoCase


class TestDashboard(EcoCase):
    def setUp(self):
        super().setUp()
        self.surplus(), self.need()
        self.run_engine()
        self.match = self.Match.search([])
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        self.trx = self.match.transaction_ids

    def test_realised_impact_counts_only_completed_exchanges(self):
        self.assertEqual(self.trx.co2_realised, 0.0, "une opportunite ou un plan n'evite encore rien")
        self.trx.action_done()
        self.assertAlmostEqual(self.trx.co2_realised, self.trx.co2_typical)
        self.assertGreater(self.trx.co2_realised, 0)

    def test_pivot_and_graph_aggregate_for_a_manager(self):
        self.trx.action_done()
        rows = self.env["ecosymbio.transaction"].read_group(
            [("state", "=", "done")], ["waste_avoided_kg:sum", "co2_realised:sum"], ["material_id"])
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["waste_avoided_kg"], 400.0)
        pipeline = self.Match.read_group([], ["quantity_kg:sum"], ["state"])
        self.assertEqual({r["state"] for r in pipeline}, {"agreed"})

    def test_dashboard_actions_and_views_exist(self):
        for xmlid in ("action_impact", "action_pipeline", "view_transaction_pivot", "view_match_graph"):
            self.assertTrue(self.env.ref("ecosymbio_ai." + xmlid))

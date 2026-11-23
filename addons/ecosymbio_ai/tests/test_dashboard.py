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


class TestSteeringDashboard(EcoCase):
    """Les donnees du tableau de bord de pilotage : agregats honnetes, jamais d'identite."""

    def setUp(self):
        super().setUp()
        self.Dash = self.env["ecosymbio.dashboard"]
        self.surplus(), self.need()
        self.run_engine()
        self.match = self.Match.search([])
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        self.trx = self.match.transaction_ids

    def test_planned_exchange_is_not_counted_as_realised(self):
        data = self.Dash.get_data("all")
        self.assertEqual(data["realised"]["count"], 0)
        self.assertEqual(data["realised"]["co2_typical"], 0.0)
        self.assertEqual(data["planned"]["count"], 1)
        self.assertGreater(data["planned"]["co2_typical"], 0)

    def test_completed_exchange_is_counted_with_its_range(self):
        self.trx.action_done()
        data = self.Dash.get_data("all")
        realised = data["realised"]
        self.assertEqual(realised["count"], 1)
        self.assertAlmostEqual(realised["kg"], 400.0)
        self.assertLessEqual(realised["co2_low"], realised["co2_typical"])
        self.assertLessEqual(realised["co2_typical"], realised["co2_high"])
        self.assertEqual(len(data["monthly"]), 12)
        self.assertAlmostEqual(sum(m["typical"] for m in data["monthly"]), realised["co2_typical"])
        self.assertEqual(data["funnel"]["agreed"], 1)

    def test_period_filter_excludes_old_exchanges(self):
        self.trx.action_done()
        self.trx.date_done = self.d(-200)
        self.assertEqual(self.Dash.get_data("30")["realised"]["count"], 0)
        self.assertEqual(self.Dash.get_data("365")["realised"]["count"], 1)

    def test_unknown_period_falls_back_to_default(self):
        self.assertEqual(self.Dash.get_data("n'importe quoi")["period"], "90")

    def test_no_company_name_leaks_into_dashboard_data(self):
        import json

        self.trx.action_done()
        blob = json.dumps(self.Dash.get_data("all"), default=str)
        for partner in (self.a, self.b):
            self.assertNotIn(partner.name, blob)

    def test_only_managers_can_open_the_dashboard(self):
        from odoo.exceptions import AccessError

        user = self.portal_user(self.a, "dash@test.eco")
        with self.assertRaises(AccessError):
            self.Dash.with_user(user).get_data("90")

    def test_exchange_without_emission_factor_is_flagged_not_counted_as_zero(self):
        self.trx.action_done()
        self.trx.co2_typical = 0.0
        realised = self.Dash.get_data("all")["realised"]
        self.assertEqual(realised["co2_missing"], 1)
        self.assertEqual(realised["co2_typical"], 0.0)


    def test_engine_block_reports_average_robustness(self):
        engine = self.Dash.get_data("all")["engine"]
        self.assertTrue(0.0 <= engine["avg_robustness"] <= 1.0)

    def test_map_has_sites_and_flows_without_names(self):
        import json

        self.a.write({"ecosymbio_latitude": 36.4, "ecosymbio_longitude": 10.7})
        self.b.write({"ecosymbio_latitude": 36.8, "ecosymbio_longitude": 10.2})
        data = self.Dash.get_data("all")["map"]
        self.assertEqual({s["id"] for s in data["sites"]} & {self.a.id, self.b.id}, {self.a.id, self.b.id})
        self.assertEqual(len(data["flows"]), 1)
        self.assertEqual(data["flows"][0]["status"], "planned")
        self.trx.action_done()
        self.assertEqual(self.Dash.get_data("all")["map"]["flows"][0]["status"], "realised")
        blob = json.dumps(self.Dash.get_data("all")["map"])
        for partner in (self.a, self.b):
            self.assertNotIn(partner.name, blob)

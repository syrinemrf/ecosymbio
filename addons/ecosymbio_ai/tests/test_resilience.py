import json

from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import BaseCase

from ..tools import resilience as R
from .common import EcoCase, EcoHttpCase


def link(supplier, receiver, kg, s_mat="m", n_mat="m", co2=0.0):
    return {"supplier": supplier, "receiver": receiver, "s_mat": s_mat, "n_mat": n_mat, "kg": kg, "co2": co2}


class TestResilienceFunctions(BaseCase):
    """Fonctions pures : aucune base de donnees."""

    def test_concentration(self):
        self.assertEqual(R.concentration([10]), 1.0)
        self.assertAlmostEqual(R.concentration([5, 5]), 0.5)
        self.assertIsNone(R.concentration([]))

    def test_stream_status(self):
        links = [link(1, 9, 100), link(2, 9, 50), link(3, 8, 70)]
        res = R.analyse(links, backups_in={(8, "m"): {}}, backups_out={})
        status = {r["company"]: r["status"] for r in res["in"]["streams"]}
        self.assertEqual(status, {9: R.SECURE, 8: R.FRAGILE})
        self.assertAlmostEqual(res["in"]["coverage"], 150 / 220)
        self.assertEqual(res["in"]["single"], 1)

    def test_current_partners_and_self_are_not_backups(self):
        links = [link(1, 9, 100)]
        res = R.analyse(links, backups_in={(9, "m"): {1: 500, 9: 500}}, backups_out={})
        self.assertEqual(res["in"]["streams"][0]["status"], R.FRAGILE, "ni le fournisseur actuel ni soi-meme")
        res = R.analyse(links, backups_in={(9, "m"): {4: 30}}, backups_out={})
        self.assertEqual(res["in"]["streams"][0]["status"], R.BACKED)

    def test_criticality_counts_only_unbacked_single_partner_flows(self):
        links = [link(1, 9, 100, co2=10), link(1, 8, 40), link(2, 8, 60)]
        res = R.analyse(links, backups_in={}, backups_out={})
        crit = {c["partner"]: c for c in res["critical"]}
        self.assertEqual(crit[1]["kg"], 100, "le flux vers 8 a deux fournisseurs : il ne compte pas")
        self.assertNotIn(2, crit)

    def test_simulation_limits_recovery_to_declared_capacity(self):
        links = [link(1, 9, 100, co2=50), link(1, 8, 100, co2=50)]
        backups = {(9, "m"): {5: 120}, (8, "m"): {5: 120}}
        sim = R.simulate(links, backups, {}, removed=1)
        self.assertEqual(sim["supply_lost_kg"], 200)
        self.assertEqual(sim["supply_recovered_kg"], 120, "le meme secours ne sert qu'une fois pour une matiere")
        self.assertAlmostEqual(sim["recovery_share"], 0.6)
        self.assertAlmostEqual(sim["co2_at_risk"], 40.0)
        self.assertEqual(sim["affected"], 2)

    def test_simulation_covers_lost_outlets(self):
        sim = R.simulate([link(1, 9, 100)], {}, {(1, "m"): {7: 30}}, removed=9)
        self.assertEqual((sim["outlet_lost_kg"], sim["outlet_recovered_kg"]), (100, 30))

    def test_simulation_of_an_isolated_member(self):
        sim = R.simulate([link(1, 9, 100)], {}, {}, removed=42)
        self.assertEqual(sim["rows"], [])
        self.assertIsNone(sim["recovery_share"])


class TestResilienceModel(EcoCase):
    def setUp(self):
        super().setUp()
        self.Res = self.env["ecosymbio.resilience"]
        self.surplus(), self.need()
        self.run_engine()
        match = self.Match.search([])
        match.action_manager_set("supplier", "accepted")
        match.action_manager_set("receiver", "accepted")
        self.trx = match.transaction_ids
        self.trx.action_done()

    def test_single_supplier_without_backup_is_fragile_then_backed(self):
        res = self.Res._summary()
        self.assertEqual(res["supply"]["fragile"], 1)
        self.assertEqual(res["critical"][0]["partner"], self.a.id)
        # un autre membre publie des chutes de coton : le preneur a desormais un secours
        self.surplus(partner=self.c, qty=300, date_from=self.d(0), date_to=self.d(60))
        res = self.Res._summary()
        self.assertEqual(res["supply"]["fragile"], 0)
        self.assertEqual(res["at_risk"][0]["status"], "backed")
        self.assertAlmostEqual(res["at_risk"][0]["backup_kg"], 300)

    def test_backup_respects_engine_distance_rule(self):
        config = self.env["ecosymbio.engine.config"]._get_active()
        config.default_max_distance_km = 50  # Gabes est a plus de 200 km de Sousse
        self.surplus(partner=self.c, qty=300)
        self.assertEqual(self.Res._summary()["supply"]["fragile"], 1)

    def test_hazardous_offer_is_never_a_backup(self):
        self.surplus(partner=self.c, material=self.m_solvent, qty=300)
        self.assertEqual(self.Res._summary()["supply"]["fragile"], 1)

    def test_simulation_is_for_managers_and_reports_without_names(self):
        sim = self.Res.simulate_failure(self.a.id)
        self.assertAlmostEqual(sim["supply_lost_kg"], 400)
        self.assertEqual(sim["supply_recovered_kg"], 0)
        blob = json.dumps(sim, default=str)
        for partner in (self.a, self.b, self.c):
            self.assertNotIn(partner.name, blob)
        user = self.portal_user(self.a, "res@test.eco")
        with self.assertRaises(AccessError):
            self.Res.with_user(user).simulate_failure(self.a.id)

    def test_company_view_is_limited_to_own_flows(self):
        view = self.Res._for_company(self.b)
        self.assertEqual(len(view["supply"]), 1)
        self.assertEqual(view["outlets"], [])
        self.assertEqual(view["supply"][0]["n_current"], 1)
        self.assertEqual(self.Res._for_company(self.c), {"supply": [], "outlets": [],
                                                         "network_coverage": 0.0})

    def test_dashboard_recommends_actions_without_names(self):
        data = self.env["ecosymbio.dashboard"].get_data("all")
        titles = " ".join(a["title"] for a in data["actions"])
        self.assertIn("Sécuriser 1 flux", titles)
        self.assertIn("Point de défaillance unique", titles)
        for action in data["actions"]:
            self.assertTrue(action["domain"] and action["model"] and action["detail"])
        blob = json.dumps(data, default=str)
        for partner in (self.a, self.b, self.c):
            self.assertNotIn(partner.name, blob)

    def test_stale_and_negative_impact_actions(self):
        other = self.surplus(partner=self.c, qty=300)
        self.need(partner=self.b, qty=300, max_distance_km=400)
        self.run_engine()
        match = self.Match.search([("surplus_id", "=", other.id)])
        self.env.cr.execute("UPDATE ecosymbio_match SET create_date = now() - interval '20 days' WHERE id = %s",
                            (match.id,))
        match.invalidate_recordset(["create_date"])
        self.trx.co2_typical = -5.0
        titles = [a["title"] for a in self.env["ecosymbio.dashboard"].get_data("all")["actions"]]
        self.assertTrue(any(t.startswith("Relancer 1 opportunité") for t in titles), titles)
        self.assertTrue(any("bilan CO₂e estimé est négatif" in t for t in titles), titles)
        self.assertTrue(any(t.startswith("Encourager 1 opportunité") for t in titles), titles)

    def test_opportunity_that_adds_a_second_supplier_is_flagged_for_the_receiver(self):
        other = self.surplus(partner=self.c, qty=300)
        self.need(partner=self.b, qty=300, max_distance_km=400)
        self.run_engine()
        match = self.Match.search([("surplus_id", "=", other.id)])
        info = self.Res._diversification(match)
        self.assertEqual(info["material"], self.m_fibre.name)
        self.assertAlmostEqual(info["kg"], 400)
        same_supplier = self.Match.search([("supplier_id", "=", self.a.id), ("state", "=", "proposed")], limit=1)
        if same_supplier:
            self.assertIsNone(self.Res._diversification(same_supplier), "le fournisseur actuel ne diversifie rien")

    def test_company_summary_has_benchmark_only_with_enough_peers(self):
        summary = self.env["ecosymbio.dashboard"]._company_summary(self.b)
        self.assertIsNone(summary["benchmark"], "deux membres actifs seulement : pas de comparaison")
        self.assertEqual(len(summary["months"]), 6)
        self.assertAlmostEqual(summary["realised_12m"]["kg"], 400)


@tagged("post_install", "-at_install")
class TestCompanyDashboardRoutes(EcoHttpCase):
    def setUp(self):
        super().setUp()
        self.surplus(), self.need()
        self.run_engine()
        match = self.Match.search([])
        match.action_manager_set("supplier", "accepted")
        match.action_manager_set("receiver", "accepted")
        match.transaction_ids.action_done()
        self.user = self.portal_user(self.b, "rb@test.eco")
        self.key = self.env["res.users.apikeys"].with_user(self.user)._generate(None, "t")

    def test_portal_dashboard_shows_supply_security(self):
        self.authenticate("rb@test.eco", "rb@test.eco")
        html = self.url_open("/my/ecosymbio").text
        self.assertIn("Sécurité de mes approvisionnements", html)
        self.assertIn("Un seul partenaire, sans secours", html)
        self.assertNotIn("TextilePro", html, "le fournisseur n'est pas nomme sur le tableau de bord")

    def test_api_summary(self):
        res = self.opener.get(self.base_url() + "/ecosymbio/api/v1/me/summary",
                              headers={"Authorization": "Bearer " + self.key}, timeout=30)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["supply_streams"][0]["status"], "fragile")
        self.assertAlmostEqual(data["realised_12_months"]["kg"], 400)
        self.assertNotIn("TextilePro", res.text)
        self.assertEqual(self.opener.get(self.base_url() + "/ecosymbio/api/v1/me/summary", timeout=30).status_code,
                         401)

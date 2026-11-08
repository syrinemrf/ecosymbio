import re

from odoo.tests import tagged

from .common import EcoHttpCase


@tagged("post_install", "-at_install")
class TestPortal(EcoHttpCase):
    def setUp(self):
        super().setUp()
        for company, login in ((self.a, "a@test.eco"), (self.b, "b@test.eco"), (self.c, "c@test.eco")):
            self.portal_user(company, login)
        self.s = self.surplus()
        self.n = self.need()
        self.run_engine()
        self.match = self.Match.search([])

    # ------------------------------------------------------------ utilitaires

    def login(self, login):
        self.opener.cookies.clear()
        self.authenticate(login, login)

    def get(self, path, **kw):
        return self.url_open(path, allow_redirects=False, **kw)

    def csrf(self, path="/my/ecosymbio"):
        html = self.url_open(path).text
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def post(self, path, data=None, csrf_from="/my/ecosymbio/surplus/new"):
        data = dict(data or {}, csrf_token=self.csrf(csrf_from))
        return self.url_open(path, data=data, allow_redirects=False)

    # ----------------------------------------------------------------- acces

    def test_anonymous_is_redirected_to_login(self):
        self.opener.cookies.clear()
        res = self.get("/my/ecosymbio")
        self.assertIn(res.status_code, (302, 303))
        self.assertIn("/web/login", res.headers["Location"])

    def test_non_member_gets_404(self):
        outsider = self.env["res.partner"].create({"name": "Outsider", "is_company": True})
        self.portal_user(outsider, "out@test.eco")
        self.login("out@test.eco")
        for path in ("/my/ecosymbio", "/my/ecosymbio/listings", "/my/ecosymbio/opportunities"):
            res = self.get(path)
            self.assertEqual(res.status_code, 404, path)
            self.assertIn("aucune entreprise membre", res.text)
        self.assertNotIn("Surplus, besoins et opportunites", self.get("/my").text)

    def test_pages_render_for_a_member(self):
        self.login("a@test.eco")
        for path in ("/my/ecosymbio", "/my/ecosymbio/listings", "/my/ecosymbio/surplus/new",
                     "/my/ecosymbio/need/new", "/my/ecosymbio/opportunities", "/my/ecosymbio/exchanges",
                     "/my/ecosymbio/opportunity/%s" % self.match.id, "/my"):
            res = self.get(path)
            self.assertEqual(res.status_code, 200, path)
        self.assertIn("EcoSymbio", self.get("/my").text)

    def test_dashboard_lists_what_awaits_my_action(self):
        self.login("a@test.eco")
        html = self.get("/my/ecosymbio").text
        self.assertIn("À faire", html)
        self.assertIn("/my/ecosymbio/opportunity/%s" % self.match.id, html)
        self.assertNotIn("Commencez par publier", html, "l'entreprise A a déjà une annonce")
        self.login("c@test.eco")
        html = self.get("/my/ecosymbio").text
        self.assertNotIn("À faire", html, "l'entreprise C n'est concernée par aucune opportunité")
        self.assertIn("Commencez par publier", html)

    def test_unused_criteria_are_not_drawn_as_zero(self):
        self.login("a@test.eco")
        html = self.get("/my/ecosymbio/opportunity/%s" % self.match.id).text
        self.assertIn("non pris en compte", html)

    def test_listing_form_has_a_note_field(self):
        self.login("a@test.eco")
        html = self.get("/my/ecosymbio/surplus/new").text
        self.assertIn('<textarea name="note"', html)
        self.assertIn("</textarea>", html)

    # ------------------------------------------------------------- annonces

    def test_company_only_sees_its_own_listings(self):
        self.login("a@test.eco")
        html = self.get("/my/ecosymbio/listings").text
        self.assertIn(self.s.reference, html)
        self.assertNotIn(self.n.reference, html)
        self.login("c@test.eco")
        html = self.get("/my/ecosymbio/listings").text
        self.assertNotIn(self.s.reference, html)

    def test_listing_company_cannot_be_spoofed(self):
        self.login("a@test.eco")
        res = self.post("/my/ecosymbio/surplus/save", {
            "material_id": self.m_cotton.id, "quantity": "120", "unit": "kg", "partner_id": self.b.id,
            "publish": "1",
        })
        self.assertEqual(res.status_code, 303)
        created = self.Surplus.search([("quantity", "=", 120)])
        self.assertEqual(created.partner_id, self.a)
        self.assertEqual(created.state, "active")

    def test_invalid_listing_shows_an_error_and_creates_nothing(self):
        self.login("a@test.eco")
        before = self.Surplus.search_count([])
        res = self.post("/my/ecosymbio/surplus/save", {"material_id": "", "quantity": "10"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.Surplus.search_count([]), before)

    def test_foreign_listing_is_not_reachable(self):
        draft = self.surplus(state="draft")
        self.login("c@test.eco")
        self.assertEqual(self.get("/my/ecosymbio/surplus/%s" % draft.id).status_code, 404)
        res = self.post("/my/ecosymbio/surplus/%s/action" % draft.id, {"action": "publish"})
        self.assertEqual(res.status_code, 404)
        self.assertEqual(draft.state, "draft")
        self.login("a@test.eco")
        self.assertEqual(self.get("/my/ecosymbio/surplus/%s" % draft.id).status_code, 200)

    def test_owner_can_publish_and_cancel(self):
        draft = self.surplus(state="draft")
        self.login("a@test.eco")
        self.post("/my/ecosymbio/surplus/%s/action" % draft.id, {"action": "publish"})
        self.assertEqual(draft.state, "active")
        self.post("/my/ecosymbio/surplus/%s/action" % draft.id, {"action": "cancel"})
        self.assertEqual(draft.state, "cancelled")

    def test_post_without_csrf_is_refused(self):
        self.login("a@test.eco")
        res = self.url_open("/my/ecosymbio/surplus/save", data={"material_id": self.m_cotton.id, "quantity": "1"},
                            allow_redirects=False)
        self.assertEqual(res.status_code, 400)

    # --------------------------------------------------- anonymat progressif

    def test_counterpart_is_anonymous_until_agreement(self):
        url = "/my/ecosymbio/opportunity/%s" % self.match.id
        self.login("a@test.eco")
        html = self.get(url).text
        self.assertNotIn("GreenBuild", html)
        self.assertNotIn("Sousse", html)
        self.assertIn("Anonyme", html)
        self.post(url + "/respond", {"decision": "interested"}, csrf_from=url)
        self.assertEqual(self.match.supplier_state, "interested")
        html = self.get(url).text
        self.assertNotIn("GreenBuild", html, "le profil sectoriel ne revele pas le nom")
        self.assertIn("Profil sectoriel", html)
        self.login("b@test.eco")
        self.post(url + "/respond", {"decision": "accepted"}, csrf_from=url)
        self.login("a@test.eco")
        self.post(url + "/respond", {"decision": "accepted"}, csrf_from=url)
        self.assertEqual(self.match.state, "agreed")
        html = self.get(url).text
        self.assertIn("GreenBuild", html)
        self.assertIn("Identité complète", html)
        self.login("b@test.eco")
        self.assertIn("TextilePro", self.get(url).text)

    def test_other_companies_cannot_see_or_answer_an_opportunity(self):
        url = "/my/ecosymbio/opportunity/%s" % self.match.id
        self.login("c@test.eco")
        self.assertEqual(self.get(url).status_code, 404)
        self.assertEqual(self.post(url + "/respond", {"decision": "accepted"}).status_code, 404)
        self.assertEqual(self.match.state, "proposed")
        self.assertNotIn("OFF/", self.get("/my/ecosymbio/opportunities").text)

    def test_unknown_decision_changes_nothing(self):
        url = "/my/ecosymbio/opportunity/%s" % self.match.id
        self.login("a@test.eco")
        self.post(url + "/respond", {"decision": "hack"}, csrf_from=url)
        self.assertEqual(self.match.supplier_state, "pending")

    def test_disclosure_cap_hides_identity_even_after_agreement(self):
        self.s.max_disclosure = "0"
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        self.login("b@test.eco")
        html = self.get("/my/ecosymbio/opportunity/%s" % self.match.id).text
        self.assertNotIn("TextilePro", html)
        self.assertNotIn("Monastir", html)

    # -------------------------------------------------------------- echanges

    def test_exchange_needs_both_confirmations(self):
        self.match.action_manager_set("supplier", "accepted")
        self.match.action_manager_set("receiver", "accepted")
        trx = self.match.transaction_ids
        self.login("a@test.eco")
        self.assertIn(trx.name, self.get("/my/ecosymbio/exchanges").text)
        self.post("/my/ecosymbio/exchange/%s/confirm" % trx.id, csrf_from="/my/ecosymbio/exchanges")
        self.assertEqual((trx.state, trx.supplier_confirmed, trx.receiver_confirmed), ("planned", True, False))
        self.login("c@test.eco")
        self.assertEqual(self.post("/my/ecosymbio/exchange/%s/confirm" % trx.id).status_code, 404)
        self.login("b@test.eco")
        self.post("/my/ecosymbio/exchange/%s/confirm" % trx.id, csrf_from="/my/ecosymbio/exchanges")
        self.assertEqual(trx.state, "done")
        html = self.get("/my/ecosymbio").text
        self.assertIn("400 kg", html)
        self.assertIn("fourchette", html)

    # ------------------------------------------------------------------ import

    def _upload(self, path, text, **data):
        data = dict(data, csrf_token=self.csrf("/my/ecosymbio/import"))
        return self.url_open(path, data=data, files={"file": ("lot.csv", text.encode(), "text/csv")},
                             allow_redirects=False)

    def test_import_preview_then_confirm(self):
        self.login("a@test.eco")
        text = "external_ref;material;quantity\nP-1;COTTON_SCRAP;40\nP-2;INCONNU;5\n"
        before = self.Surplus.search_count([])
        res = self._upload("/my/ecosymbio/import/preview", text, kind="surplus")
        self.assertEqual(res.status_code, 200)
        self.assertIn("Matière inconnue", res.text)
        self.assertEqual(self.Surplus.search_count([]), before, "l'apercu n'enregistre rien")
        payload = re.search(r'<textarea[^>]*name="payload"[^>]*>(.*?)</textarea>', res.text, re.S).group(1)
        import html as _html
        res = self.post("/my/ecosymbio/import/confirm", {"kind": "surplus", "payload": _html.unescape(payload)},
                        csrf_from="/my/ecosymbio/import")
        self.assertEqual(res.status_code, 200)
        created = self.Surplus.search([("external_ref", "=", "P-1")])
        self.assertEqual((created.partner_id, created.state), (self.a, "draft"))
        self.assertFalse(self.Surplus.search([("external_ref", "=", "P-2")]))

    def test_import_template_and_non_member(self):
        self.login("a@test.eco")
        res = self.get("/my/ecosymbio/import/template/need.csv")
        self.assertEqual(res.status_code, 200)
        self.assertIn("max_distance_km", res.text)
        self.assertEqual(self.get("/my/ecosymbio/import/template/other.csv").status_code, 404)
        outsider = self.env["res.partner"].create({"name": "Outsider 2", "is_company": True})
        self.portal_user(outsider, "out2@test.eco")
        self.login("out2@test.eco")
        self.assertEqual(self.get("/my/ecosymbio/import").status_code, 404)

    def test_import_page_renders(self):
        self.login("a@test.eco")
        self.assertIn("Importer des annonces", self.get("/my/ecosymbio/import").text)

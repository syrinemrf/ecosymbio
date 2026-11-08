import json

from odoo.tests import tagged

from .common import EcoHttpCase

BASE = "/ecosymbio/api/v1"


@tagged("post_install", "-at_install")
class TestApi(EcoHttpCase):
    def setUp(self):
        super().setUp()
        self.keys = {}
        for company, login in ((self.a, "ka@test.eco"), (self.b, "kb@test.eco"), (self.c, "kc@test.eco")):
            user = self.portal_user(company, login)
            self.keys[login[1]] = self.env["res.users.apikeys"].with_user(user)._generate(None, "test")
        self.s, self.n = self.surplus(), self.need()
        self.run_engine()
        self.match = self.Match.search([])

    def call(self, who, method, path, body=None, key=None):
        headers = {"Content-Type": "application/json"}
        token = key if key is not None else self.keys.get(who)
        if token:
            headers["Authorization"] = "Bearer " + token
        res = self.opener.request(method, self.base_url() + BASE + path, headers=headers, allow_redirects=False,
                                  data=json.dumps(body) if body is not None else None, timeout=30)
        return res.status_code, (res.json() if res.content else None)

    def test_authentication(self):
        self.assertEqual(self.call(None, "GET", "/surplus")[0], 401)
        self.assertEqual(self.call(None, "GET", "/surplus", key="nope")[0], 401)
        self.assertEqual(self.call("a", "GET", "/surplus")[0], 200)

    def test_internal_user_is_refused(self):
        admin_key = self.env["res.users.apikeys"].with_user(self.env.ref("base.user_admin"))._generate(None, "t")
        self.assertEqual(self.call(None, "GET", "/surplus", key=admin_key)[0], 403)

    def test_listings_are_scoped_to_the_company(self):
        status, data = self.call("a", "GET", "/surplus")
        self.assertEqual([r["id"] for r in data], [self.s.id])
        self.assertEqual(self.call("c", "GET", "/surplus")[1], [])
        self.assertEqual(self.call("b", "GET", "/need")[1][0]["id"], self.n.id)

    def test_import_through_json(self):
        body = [{"external_ref": "J-1", "material": "COTTON_SCRAP", "quantity": 12, "partner_id": self.c.id},
                {"external_ref": "J-2", "material": "NOPE", "quantity": 1}]
        status, data = self.call("a", "POST", "/surplus?publish=1", body)
        self.assertEqual(status, 207)
        self.assertEqual([r["status"] for r in data["results"]], ["created", "error"])
        created = self.Surplus.search([("external_ref", "=", "J-1")])
        self.assertEqual((created.partner_id, created.state), (self.a, "active"))
        again = {"external_ref": "J-1", "material": "COTTON_SCRAP", "quantity": 13}
        status, data = self.call("a", "POST", "/surplus", again)
        self.assertEqual((status, data["results"][0]["status"]), (200, "updated"))
        self.assertEqual(created.quantity, 13)

    def test_bad_body(self):
        self.assertEqual(self.call("a", "POST", "/surplus", None)[0], 400)

    def test_opportunity_is_anonymous_then_revealed(self):
        status, data = self.call("a", "GET", "/opportunities/%s" % self.match.id)
        self.assertEqual((status, data["disclosure_level"]), (200, 0))
        self.assertNotIn("GreenBuild", json.dumps(data))
        self.assertNotIn("Sousse", json.dumps(data))
        self.assertEqual(data["allowed_decisions"], ["interested", "accepted", "refused"])
        self.call("a", "POST", "/opportunities/%s/respond" % self.match.id, {"decision": "accepted"})
        status, data = self.call("b", "POST", "/opportunities/%s/respond" % self.match.id, {"decision": "accepted"})
        self.assertEqual((status, data["state"], data["disclosure_level"]), (200, "agreed", 2))
        self.assertIn("TextilePro", json.dumps(data))

    def test_score_keys_are_stable_and_unused_criteria_are_listed(self):
        _status, data = self.call("a", "GET", "/opportunities/%s" % self.match.id)
        self.assertEqual(set(data["score_detail"]), {"material", "quantity", "distance", "date", "eco", "precedent"})
        self.assertIn("material", data["criteria_used"])
        self.assertNotIn("precedent", data["criteria_used"], "aucun code NACE : le critère n'est pas pris en compte")

    def test_exchange_needs_both_companies_to_confirm(self):
        for who in ("a", "b"):
            self.call(who, "POST", "/opportunities/%s/respond" % self.match.id, {"decision": "accepted"})
        _status, rows = self.call("a", "GET", "/exchanges")
        self.assertEqual(len(rows), 1)
        trx_id = rows[0]["id"]
        self.assertTrue(rows[0]["can_confirm"])
        self.assertEqual(self.call("c", "POST", "/exchanges/%s/confirm" % trx_id)[0], 404)
        self.assertEqual(self.call("c", "GET", "/exchanges")[1], [])
        _status, data = self.call("a", "POST", "/exchanges/%s/confirm" % trx_id)
        self.assertEqual((data["state"], data["i_confirmed"], data["they_confirmed"]), ("planned", True, False))
        _status, data = self.call("b", "POST", "/exchanges/%s/confirm" % trx_id)
        self.assertEqual(data["state"], "done")

    def test_other_company_cannot_read_or_answer(self):
        self.assertEqual(self.call("c", "GET", "/opportunities/%s" % self.match.id)[0], 404)
        self.assertEqual(self.call("c", "POST", "/opportunities/%s/respond" % self.match.id,
                                   {"decision": "accepted"})[0], 404)
        self.assertEqual(self.call("c", "GET", "/opportunities")[1], [])
        self.assertEqual(self.match.state, "proposed")

    def test_invalid_decision_and_materials(self):
        self.assertEqual(self.call("a", "POST", "/opportunities/%s/respond" % self.match.id,
                                   {"decision": "hack"})[0], 422)
        status, data = self.call("a", "GET", "/materials")
        self.assertEqual(status, 200)
        self.assertIn("COTTON_SCRAP", [m["code"] for m in data])

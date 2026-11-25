import json
import re

from odoo.addons.ecosymbio_ai.tests.common import EcoHttpCase
from odoo.tests import tagged


@tagged("post_install", "-at_install", "ecosymbio_ai_assistant")
class TestRoutes(EcoHttpCase):
    def setUp(self):
        super().setUp()
        self.user = self.portal_user(self.a, "qa@test.eco")
        self.key = self.env["res.users.apikeys"].with_user(self.user)._generate(None, "test")

    def login(self, login):
        self.opener.cookies.clear()
        self.authenticate(login, login)

    def csrf(self):
        html = self.url_open("/my/ecosymbio/surplus/new").text
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def test_form_contains_the_assistant(self):
        self.login("qa@test.eco")
        html = self.url_open("/my/ecosymbio/surplus/new").text
        self.assertIn('id="qualify_box"', html)
        paths = [a[0] for a in self.env["ir.asset"]._get_asset_paths("web.assets_frontend", {})]
        self.assertTrue(any(str(p).endswith("ecosymbio_ai_assistant/static/src/js/qualify.js") for p in paths))
        self.assertIn('id="material_id"', html)

    def test_portal_route_suggests_and_creates_nothing(self):
        self.login("qa@test.eco")
        before = self.env["ecosymbio.surplus"].search_count([])
        res = self.url_open("/my/ecosymbio/qualify",
                            data={"description": "chutes de tissu en coton", "csrf_token": self.csrf()})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["suggestions"][0]["id"], self.m_cotton.id)
        self.assertEqual(self.env["ecosymbio.surplus"].search_count([]), before)

    def test_portal_route_refuses_non_members_and_anonymous(self):
        outsider = self.env["res.partner"].create({"name": "Outsider", "is_company": True})
        self.portal_user(outsider, "out2@test.eco")
        self.login("out2@test.eco")
        res = self.url_open("/my/ecosymbio/qualify", data={"description": "coton", "csrf_token": self.csrf_any()},
                            allow_redirects=False)
        self.assertEqual(res.status_code, 404)

    def csrf_any(self):
        return re.search(r'name="csrf_token" value="([^"]+)"', self.url_open("/my/account").text).group(1)

    def test_api_route(self):
        url = self.base_url() + "/ecosymbio/api/v1/materials/suggest"
        headers = {"Authorization": "Bearer " + self.key}
        res = self.opener.get(url, params={"q": "ferraille d'acier"}, headers=headers, timeout=30)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["suggestions"][0]["id"], self.m_steel.id)
        self.assertEqual(self.opener.get(url, params={"q": "x"}, timeout=30).status_code, 401)
        self.assertEqual(json.loads(self.opener.get(url, params={"q": ""}, headers=headers, timeout=30).text)
                         ["suggestions"], [])

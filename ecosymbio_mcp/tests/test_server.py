import asyncio
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from ecosymbio_mcp.client import EcoSymbioClient, EcoSymbioError
from ecosymbio_mcp.server import build_server

SEEN = []
KEY = "secret-key-123"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        SEEN.append((self.command, self.path, body, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "Bearer " + KEY:
            return self._send(401, {"error": "Clé d'API invalide ou expirée."})
        if self.path.endswith("/opportunities/404"):
            return self._send(404, {"error": "Introuvable."})
        if "/surplus" in self.path and self.command == "POST":
            return self._send(207, {"ok": False, "results": [{"index": 1, "status": "error", "errors": ["x"]}]})
        return self._send(200, [{"id": 1}] if self.command == "GET" else {"id": 1})

    do_GET = do_POST = _handle


class TestMcp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        cls.url = "http://127.0.0.1:%d" % cls.httpd.server_port
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def setUp(self):
        SEEN.clear()
        self.client = EcoSymbioClient(self.url, KEY)
        self.mcp = build_server(self.client)

    def call(self, name, args=None):
        return asyncio.run(self.mcp.call_tool(name, args or {}))

    def test_configuration_is_validated(self):
        with self.assertRaises(EcoSymbioError):
            EcoSymbioClient("", "")
        with self.assertRaises(EcoSymbioError):
            EcoSymbioClient("http://exemple.org", KEY)          # http distant refusé
        EcoSymbioClient("https://exemple.org", KEY)             # https accepté
        EcoSymbioClient("http://localhost:8069", KEY)           # http local accepté

    def test_errors_never_leak_the_key(self):
        bad = EcoSymbioClient(self.url, "autre-cle")
        with self.assertRaises(EcoSymbioError) as ctx:
            bad.request("GET", "/materials")
        self.assertEqual(ctx.exception.status, 401)
        self.assertNotIn("autre-cle", str(ctx.exception))
        with self.assertRaises(EcoSymbioError) as ctx:
            self.client.request("GET", "/opportunities/404")
        self.assertEqual(ctx.exception.status, 404)

    def test_tools_are_declared_with_the_right_safety_hints(self):
        tools = {t.name: t for t in asyncio.run(self.mcp.list_tools())}
        self.assertEqual(set(tools), {
            "list_materials", "list_my_listings", "publish_listing", "list_opportunities", "get_opportunity",
            "respond_to_opportunity", "list_exchanges", "confirm_exchange", "get_my_summary"})
        for name in ("list_materials", "list_my_listings", "list_opportunities", "get_opportunity", "list_exchanges",
                     "get_my_summary"):
            self.assertTrue(tools[name].annotations.readOnlyHint, name)
        for name in ("publish_listing", "respond_to_opportunity", "confirm_exchange"):
            self.assertFalse(tools[name].annotations.readOnlyHint, name)
            self.assertIn("accord", tools[name].description.lower(), "doit rappeler de demander l'accord")

    def test_read_tool_calls_the_api_with_the_bearer_key(self):
        self.call("list_opportunities")
        self.assertEqual(SEEN[-1][:2], ("GET", "/ecosymbio/api/v1/opportunities"))
        self.assertEqual(SEEN[-1][3], "Bearer " + KEY)

    def test_summary_tool_reads_the_company_dashboard(self):
        self.call("get_my_summary")
        self.assertEqual(SEEN[-1][:2], ("GET", "/ecosymbio/api/v1/me/summary"))

    def test_publish_builds_the_right_request_for_each_kind(self):
        self.call("publish_listing", {"kind": "need", "material": "STEEL_SCRAP", "quantity": 2, "unit": "t",
                                      "max_distance_km": 120, "external_ref": "ERP-7"})
        method, path, body, _ = SEEN[-1]
        self.assertEqual((method, path), ("POST", "/ecosymbio/api/v1/need?publish=1"))
        self.assertEqual(body["max_distance_km"], 120)
        self.assertNotIn("unit_price", body, "un besoin n'a pas de prix d'offre")
        self.assertEqual(body["external_ref"], "ERP-7")
        self.call("publish_listing", {"kind": "surplus", "material": "STEEL_SCRAP", "quantity": 5, "publish": False})
        self.assertEqual(SEEN[-1][1], "/ecosymbio/api/v1/surplus")
        self.assertNotIn("max_distance_km", SEEN[-1][2])

    def test_partial_import_returns_the_line_details(self):
        result = self.call("publish_listing", {"kind": "surplus", "material": "X", "quantity": 1})
        self.assertIn("errors", json.dumps(result, default=str))

    def test_invalid_arguments_are_refused_before_any_request(self):
        for name, args in (("respond_to_opportunity", {"match_id": 1, "decision": "peut-etre"}),
                           ("list_my_listings", {"kind": "autre"})):
            with self.assertRaises(Exception):
                self.call(name, args)
        self.assertEqual(SEEN, [])


if __name__ == "__main__":
    unittest.main()

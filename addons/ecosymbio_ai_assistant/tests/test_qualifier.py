from unittest.mock import MagicMock, patch

import requests

from odoo.addons.ecosymbio_ai.tests.common import EcoCase
from odoo.addons.ecosymbio_ai_assistant.models.qualifier import normalise, stem, tokens
from odoo.tests import tagged

PARAM = "ecosymbio_ai_assistant."


@tagged("post_install", "-at_install", "ecosymbio_ai_assistant")
class TestQualifier(EcoCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Q = cls.env["ecosymbio.qualifier"]

    def ids(self, text, **kw):
        return [s["id"] for s in self.Q.suggest(text, **kw)]

    # ------------------------------------------------------------ fonctions pures

    def test_normalise_and_tokens(self):
        self.assertEqual(normalise("Chutes d'acier, Éco!"), "chutes d acier eco")
        self.assertEqual(stem("chutes"), "chute")
        self.assertEqual(stem("bois"), "boi")                 # racinisation minimale, appliquee des deux cotes
        self.assertEqual(tokens("Les chutes de coton"), ["chute", "coton"])
        self.assertEqual(tokens(""), [])
        self.assertEqual(tokens(None), [])

    # ------------------------------------------------------------ regles

    def test_exact_name_is_found_first(self):
        out = self.Q.suggest("Chutes de coton")
        self.assertEqual(out[0]["id"], self.m_cotton.id)
        self.assertEqual(out[0]["confidence"], "élevée")
        self.assertTrue(any("figure dans la description" in r for r in out[0]["reasons"]))

    def test_free_text_and_synonym(self):
        self.assertEqual(self.ids("nous avons des chutes de tissu en coton de notre atelier")[0], self.m_cotton.id)
        self.assertEqual(self.ids("ferraille d'acier de notre atelier")[0], self.m_steel.id)

    def test_english_synonym(self):
        self.assertEqual(self.ids("cotton offcuts from our factory")[0], self.m_cotton.id)

    def test_plural_and_accents(self):
        self.assertEqual(self.ids("CHUTE DE COTON")[0], self.m_cotton.id)
        self.assertEqual(self.ids("fibres textiles recyclees")[0], self.m_fibre.id)

    def test_hazardous_material_is_flagged(self):
        out = self.Q.suggest("solvant usagé de nettoyage")
        self.assertEqual(out[0]["id"], self.m_solvent.id)
        self.assertTrue(out[0]["hazardous"])

    def test_nothing_reliable_returns_empty(self):
        self.assertEqual(self.Q.suggest("xyzzy plugh"), [])
        self.assertEqual(self.Q.suggest(""), [])
        self.assertEqual(self.Q.suggest(None), [])
        self.assertEqual(self.Q.suggest("le la de"), [])

    def test_limit_and_ordering(self):
        out = self.Q.suggest("chutes de coton polyester", limit=2)
        self.assertLessEqual(len(out), 2)
        self.assertEqual([s["score"] for s in out], sorted((s["score"] for s in out), reverse=True))

    def test_description_is_truncated(self):
        self.assertEqual(self.ids("chutes de coton " + "x" * 10000)[0], self.m_cotton.id)

    def test_new_synonym_is_used(self):
        self.m_cotton.synonyms = "bouts de toile écrue"
        self.assertEqual(self.ids("bouts de toile ecrue")[0], self.m_cotton.id)

    def test_every_suggestion_is_explained(self):
        for s in self.Q.suggest("déchets de bois de menuiserie"):
            self.assertTrue(s["reasons"])
            self.assertGreaterEqual(s["score"], 0.35)

    def test_suggest_creates_nothing(self):
        before = (self.Surplus.search_count([]), self.Need.search_count([]))
        self.Q.suggest("chutes de coton")
        self.assertEqual((self.Surplus.search_count([]), self.Need.search_count([])), before)

    def test_seed_synonyms_cover_every_reference_material(self):
        empty = self.env["ecosymbio.material"].search([("synonyms", "in", (False, ""))])
        self.assertFalse(empty.mapped("name"))

    # ------------------------------------------------------------ verification par modele (simulee)

    def enable_llm(self, **extra):
        icp = self.env["ir.config_parameter"].sudo()
        for k, v in dict({"llm_enabled": "1", "llm_api_key": "k", "llm_model": "m"}, **extra).items():
            icp.set_param(PARAM + k, v)

    def reply(self, text):
        resp = MagicMock()
        resp.json.return_value = {"content": [{"type": "text", "text": text}]}
        return resp

    def test_llm_is_off_by_default(self):
        with patch("requests.post") as post:
            self.Q.suggest("chutes de coton")
        post.assert_not_called()

    def test_llm_needs_key_and_model(self):
        self.enable_llm(llm_api_key="")
        with patch("requests.post") as post:
            out = self.Q.suggest("chutes de coton")
        post.assert_not_called()
        self.assertEqual(out[0]["id"], self.m_cotton.id)

    def test_llm_choice_is_reported(self):
        self.enable_llm()
        text = '{"material_id": %d, "reason": "tissu en coton"}' % self.m_cotton.id
        with patch("requests.post", return_value=self.reply(text)) as post:
            out = self.Q.suggest("chutes de tissu en coton")
        self.assertEqual(out[0]["llm"], {"agrees": True, "reason": "tissu en coton"})
        sent = post.call_args.kwargs["json"]
        self.assertNotIn("TextilePro", str(sent))
        self.assertEqual(post.call_args.kwargs["headers"]["x-api-key"], "k")

    def test_llm_cannot_invent_a_material(self):
        self.enable_llm()
        with patch("requests.post", return_value=self.reply('{"material_id": 999999, "reason": "x"}')):
            out = self.Q.suggest("chutes de coton")
        self.assertEqual(out[0]["id"], self.m_cotton.id)
        self.assertIsNone(out[0]["llm"])

    def test_llm_errors_fall_back_to_rules(self):
        self.enable_llm()
        for side in (requests.Timeout("t"), requests.ConnectionError("c")):
            with patch("requests.post", side_effect=side):
                self.assertEqual(self.ids("chutes de coton")[0], self.m_cotton.id)
        for bad in ("pas du json", "[1, 2]", "null"):
            with patch("requests.post", return_value=self.reply(bad)):
                self.assertEqual(self.ids("chutes de coton")[0], self.m_cotton.id)
        broken = MagicMock()
        broken.json.return_value = {"unexpected": True}
        with patch("requests.post", return_value=broken):
            self.assertEqual(self.ids("chutes de coton")[0], self.m_cotton.id)

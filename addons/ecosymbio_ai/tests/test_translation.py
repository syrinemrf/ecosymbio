"""Traduction francaise du back-office : fichier valide, libelles cles traduits."""
from odoo.tests.common import BaseCase
from odoo.tools import file_open
from odoo.tools.translate import TranslationFileReader


class TestFrenchTranslation(BaseCase):
    def _entries(self):
        with file_open("ecosymbio_ai/i18n/fr.po", "rb") as handle:
            return {row["src"]: row["value"] for row in TranslationFileReader(handle, fileformat="po")}

    def test_key_labels_are_translated(self):
        entries = self._entries()
        self.assertEqual(entries.get("Steering dashboard"), "Tableau de bord de pilotage")
        self.assertEqual(entries.get("Robustness to weights"), "Robustesse aux poids")
        self.assertEqual(entries.get("Only EcoSymbio managers can run the engine."),
                         "Seuls les gestionnaires EcoSymbio peuvent lancer le moteur.")

    def test_no_english_error_message_is_left_untranslated(self):
        entries = self._entries()
        for source in ("The six weights must sum to 1.", "This opportunity is closed.", "Unknown decision."):
            self.assertTrue(entries.get(source), source)

"""Formules du cahier des charges verifiees sur des cas calcules a la main (aucune base requise)."""
from datetime import date

from odoo.tests.common import BaseCase

from ..tools import scoring

W = {"material": 0.35, "quantity": 0.25, "distance": 0.15, "date": 0.10, "eco": 0.15}


class TestScoring(BaseCase):
    def test_haversine_paris_london(self):
        # Distance orthodromique Paris - Londres : environ 343,5 km
        self.assertAlmostEqual(scoring.haversine_km(48.8566, 2.3522, 51.5074, -0.1278), 343.5, delta=1.0)

    def test_haversine_zero(self):
        self.assertEqual(scoring.haversine_km(35.0, 10.0, 35.0, 10.0), 0.0)

    def test_wu_palmer_siblings(self):
        # Deux matieres sous deux categories soeurs d'une meme racine :
        # profondeurs 2 + 1 = 3 chacune, ancetre commun de profondeur 1 -> 2*1/(3+3)
        self.assertAlmostEqual(scoring.wu_palmer("1/2/", "1/3/"), 1 / 3)

    def test_wu_palmer_same_category_different_material(self):
        # Meme categorie de profondeur 2, matieres feuilles : 2*2/(3+3)
        self.assertAlmostEqual(scoring.wu_palmer("1/2/", "1/2/"), 2 / 3)

    def test_wu_palmer_disjoint_roots(self):
        self.assertEqual(scoring.wu_palmer("1/2/", "9/"), 0.0)

    def test_quantity_score(self):
        self.assertEqual(scoring.quantity_score(500, 400), 1.0)
        self.assertEqual(scoring.quantity_score(200, 400), 0.5)
        self.assertEqual(scoring.quantity_score(200, 0), 0.0)

    def test_distance_score(self):
        self.assertAlmostEqual(scoring.distance_score(50, 200), 0.75)
        self.assertEqual(scoring.distance_score(300, 200), 0.0)

    def test_date_score_full_and_partial(self):
        need = (date(2026, 2, 1), date(2026, 2, 28))
        self.assertEqual(scoring.date_score(date(2026, 1, 1), date(2026, 3, 1), *need), 1.0)
        # recouvrement du 15 au 28 fevrier = 14 jours sur 28
        self.assertAlmostEqual(scoring.date_score(date(2026, 2, 15), date(2026, 3, 1), *need), 0.5)
        self.assertEqual(scoring.date_score(date(2026, 3, 1), date(2026, 4, 1), *need), 0.0)

    def test_date_score_open_windows(self):
        need = (date(2026, 2, 1), date(2026, 2, 28))
        self.assertIsNone(scoring.date_score(None, None, None, None))
        self.assertEqual(scoring.date_score(date(2026, 1, 1), None, *need), 1.0)
        self.assertEqual(scoring.date_score(date(2026, 3, 5), None, *need), 0.0)

    def test_combine_all_scores(self):
        scores = {"material": 1.0, "quantity": 0.5, "distance": 0.5, "date": 1.0, "eco": 0.0}
        final, used = scoring.combine(scores, W)
        # 0.35 + 0.125 + 0.075 + 0.10 + 0 = 0.65
        self.assertAlmostEqual(final, 0.65)
        self.assertAlmostEqual(sum(used.values()), 1.0)

    def test_combine_renormalises_missing_score(self):
        scores = {"material": 1.0, "quantity": 0.5, "distance": None, "date": 1.0, "eco": 0.0}
        final, used = scoring.combine(scores, W)
        # poids restants 0.35+0.25+0.10+0.15 = 0.85 ; somme ponderee 0.575 ; 0.575/0.85
        self.assertAlmostEqual(final, 0.575 / 0.85)
        self.assertNotIn("distance", used)

    def test_net_co2(self):
        # 1000 kg, vierge 2.0, preparation 0.5, 100 km, 0.1 kg/(t.km) : 1500 - 10
        self.assertAlmostEqual(scoring.net_co2_kg(1000, 2.0, 0.5, 100, 0.1), 1490.0)

    def test_net_co2_can_be_negative(self):
        self.assertLess(scoring.net_co2_kg(1000, 0.1, 0.5, 100, 0.1), 0)

    def test_distance_band(self):
        self.assertEqual(scoring.distance_band(10), "moins de 25 km")
        self.assertEqual(scoring.distance_band(150), "100 a 300 km")
        self.assertEqual(scoring.distance_band(450), "plus de 300 km")

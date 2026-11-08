import json

from ..tools import scoring
from .common import EcoCase


class TestEngine(EcoCase):
    def test_reference_scenario_produces_expected_opportunity(self):
        """TextilePro 500 kg de chutes de coton, GreenBuild 400 kg de fibres recyclees."""
        s, n = self.surplus(), self.need()
        run = self.run_engine()
        match = self.Match.search([("surplus_id", "=", s.id), ("need_id", "=", n.id)])
        self.assertEqual(len(match), 1)
        self.assertEqual(run.n_created, 1)
        self.assertEqual(match.state, "proposed")
        self.assertEqual(match.disclosure_level, "0")
        self.assertAlmostEqual(match.quantity_kg, 400.0)
        # Scores recalcules a la main a partir des formules et des donnees de reference
        d = scoring.haversine_km(35.7643, 10.8113, 35.8256, 10.6370)
        self.assertAlmostEqual(match.score_material, 0.95)  # compatibilite explicite
        self.assertAlmostEqual(match.score_quantity, 1.0, places=2)
        self.assertAlmostEqual(match.score_distance, round(1 - d / 150, 2), places=2)
        self.assertAlmostEqual(match.score_date, 1.0, places=2)
        virgin = self.env.ref("ecosymbio_ai.f_virgin_recycled_fibre").typical
        road = self.env.ref("ecosymbio_ai.f_transport_road").typical
        per_kg = virgin - 0.0 - d / 1000 * road  # aucun facteur de preparation pour les textiles dans la source
        self.assertAlmostEqual(match.score_eco, round(per_kg / virgin, 2), places=2)
        expected = 0.35 * 0.95 + 0.25 * 1 + 0.15 * (1 - d / 150) + 0.10 * 1 + 0.15 * (per_kg / virgin)
        self.assertAlmostEqual(match.final_score, expected, places=2)
        self.assertIn("Score global", match.explanation)

    def test_impact_range_is_ordered_and_flagged(self):
        self.surplus(), self.need()
        self.run_engine()
        match = self.Match.search([])
        self.assertLessEqual(match.co2_low, match.co2_typical)
        self.assertLessEqual(match.co2_typical, match.co2_high)
        self.assertGreater(match.co2_typical, 0)
        self.assertTrue(match.co2_validated, "Chaque facteur est tracable jusqu'a une cellule de la source")
        self.assertIn("facteur de substitution", match.explanation, "le proxy textile doit etre signale")
        self.assertIn("préparation absent", match.explanation)

    def test_impact_absent_without_virgin_factor(self):
        self.env.ref("ecosymbio_ai.f_virgin_recycled_fibre").unlink()
        self.surplus(), self.need()
        self.run_engine()
        match = self.Match.search([])
        self.assertEqual(len(match), 1)
        self.assertNotIn("eco", match.available_scores.split(","))
        self.assertIn("impact", match.explanation)

    def test_unvalidated_factor_is_flagged(self):
        self.env.ref("ecosymbio_ai.f_virgin_recycled_fibre").validated = False
        self.surplus(), self.need()
        self.run_engine()
        match = self.Match.search([])
        self.assertFalse(match.co2_validated)
        self.assertIn("a valider", match.explanation)

    def test_pet_impact_uses_closed_loop_difference(self):
        """PET : 3,86158 (primaire) - 2,21158 (boucle fermee) = 1,65 kg CO2e/kg avant transport."""
        flakes = self.env.ref("ecosymbio_ai.mat_pet_flakes")
        virgin = self.env.ref("ecosymbio_ai.mat_pet_virgin")
        est = self.env["ecosymbio.impact"]._estimate(flakes, virgin, 1000.0, 0.0)
        self.assertAlmostEqual(est["typical"], 1650.0, places=3)
        self.assertLess(est["low"], est["typical"])
        self.assertGreater(est["high"], est["typical"])

    def test_engine_is_idempotent(self):
        self.surplus(), self.need()
        first = self.run_engine()
        second = self.run_engine()
        self.assertEqual(first.n_created, 1)
        self.assertEqual((second.n_created, second.n_updated, second.n_expired), (0, 0, 0))
        self.assertEqual(self.Match.search_count([]), 1)

    def test_run_freezes_parameters(self):
        self.surplus(), self.need()
        run = self.run_engine()
        snapshot = json.loads(run.config_snapshot)
        self.assertAlmostEqual(sum(snapshot["weights"].values()), 1.0)

    def test_impact_estimate_includes_transport(self):
        flakes = self.env.ref("ecosymbio_ai.mat_pet_flakes")
        virgin = self.env.ref("ecosymbio_ai.mat_pet_virgin")
        road = self.env.ref("ecosymbio_ai.f_transport_road").typical
        est = self.env["ecosymbio.impact"]._estimate(flakes, virgin, 1000.0, 200.0)
        self.assertAlmostEqual(est["typical"], 1650.0 - 1.0 * 200.0 * road, places=3)

    def _eliminated(self, run):
        return json.loads(run.elimination_detail)

    def test_incompatible_materials_are_eliminated(self):
        self.surplus(material=self.m_steel), self.need()
        run = self.run_engine()
        self.assertEqual(self.Match.search_count([]), 0)
        self.assertEqual(self._eliminated(run).get("material"), 1)

    def test_hazardous_material_needs_consent(self):
        solvent_need = self.env.ref("ecosymbio_ai.mat_used_oil")
        self.surplus(material=self.m_solvent)
        n = self.need(material=solvent_need, accept_hazardous=False)
        run = self.run_engine()
        self.assertEqual(self._eliminated(run).get("hazard"), 1)
        n.accept_hazardous = True
        self.run_engine()
        self.assertEqual(self.Match.search_count([]), 1)

    def test_distance_limit_is_enforced(self):
        self.surplus(), self.need(max_distance_km=5)
        run = self.run_engine()
        self.assertEqual(self._eliminated(run).get("distance"), 1)

    def test_quality_tolerance_is_enforced(self):
        moisture = self.env.ref("ecosymbio_ai.param_moisture")
        s = self.surplus()
        n = self.need()
        s.spec_line_ids = [(0, 0, {"parameter_id": moisture.id, "value": 15.0})]
        n.spec_line_ids = [(0, 0, {"parameter_id": moisture.id, "has_max": True, "max_value": 10.0})]
        run = self.run_engine()
        self.assertEqual(self._eliminated(run).get("spec"), 1)
        s.spec_line_ids.value = 8.0
        self.run_engine()
        self.assertEqual(self.Match.search_count([("state", "=", "proposed")]), 1)

    def test_minimum_lot_is_enforced(self):
        self.surplus(min_lot_kg=450), self.need()
        run = self.run_engine()
        self.assertEqual(self._eliminated(run).get("lot"), 1)

    def test_price_ceiling_is_enforced(self):
        self.surplus(unit_price=0.50), self.need(max_price_per_kg=0.20)
        run = self.run_engine()
        self.assertEqual(self._eliminated(run).get("price"), 1)

    def test_same_company_never_matches_itself(self):
        self.surplus(partner=self.a), self.need(partner=self.a)
        run = self.run_engine()
        self.assertEqual(self._eliminated(run).get("same_company"), 1)

    def test_window_without_overlap_is_eliminated(self):
        self.surplus(date_from=self.d(100), date_to=self.d(200)), self.need()
        run = self.run_engine()
        self.assertEqual(self._eliminated(run).get("date"), 1)

    def test_greedy_allocation_splits_a_surplus(self):
        s = self.surplus(qty=500)
        n_close = self.need(qty=400)
        n_far = self.need(partner=self.c, qty=300, max_distance_km=900)
        self.run_engine()
        close = self.Match.search([("need_id", "=", n_close.id)])
        far = self.Match.search([("need_id", "=", n_far.id)])
        self.assertAlmostEqual(close.quantity_kg, 400.0)
        self.assertAlmostEqual(far.quantity_kg, 100.0)
        self.assertLessEqual(close.quantity_kg + far.quantity_kg, s.quantity_kg)

    def test_unit_conversion(self):
        s = self.surplus(qty=2, unit="t")
        self.assertEqual(s.quantity_kg, 2000.0)

    def test_cancelled_listing_expires_open_opportunity(self):
        self.surplus()
        n = self.need()
        self.run_engine()
        n.action_cancel()
        run = self.run_engine()
        self.assertEqual(run.n_expired, 1)
        self.assertEqual(self.Match.search([]).state, "expired")

    def test_engine_config_weights_must_sum_to_one(self):
        from odoo.exceptions import ValidationError
        cfg = self.env["ecosymbio.engine.config"]._get_active()
        with self.assertRaises(ValidationError):
            cfg.w_material = 0.9

    def test_missing_coordinates_do_not_penalise(self):
        self.a.ecosymbio_latitude = self.a.ecosymbio_longitude = 0.0
        self.surplus(), self.need()
        self.run_engine()
        match = self.Match.search([])
        self.assertNotIn("distance", match.available_scores.split(","))
        self.assertIn("distance inconnue", match.explanation)

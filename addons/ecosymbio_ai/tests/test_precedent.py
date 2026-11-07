from ..tools import precedent as P
from .common import EcoCase

CORPUS = [
    {"ref": "1,1,1", "case": "1", "label": "Auteur A (2010)", "country": "Italy", "ewc": ("100202",),
     "donor": "2410", "receiver": "2351", "waste": "Slag"},
    {"ref": "1,1,2", "case": "1", "label": "Auteur A (2010)", "country": "Italy", "ewc": ("100202",),
     "donor": "2410", "receiver": "4211", "waste": "Slag"},
    {"ref": "2,2,1", "case": "2", "label": "Auteur B (2012)", "country": "Spain", "ewc": ("020399",),
     "donor": "1041", "receiver": "0141", "waste": "Oil mill water"},
]


class TestPrecedentTools(EcoCase):
    """Formules pures : verifiables a la main."""

    def test_code_similarity_follows_the_hierarchy(self):
        self.assertEqual(P.code_sim("100202", "100202", P.EWC_LEVELS), 1.0)
        self.assertAlmostEqual(P.code_sim("100202", "100201", P.EWC_LEVELS), 2 / 3)   # meme sous-chapitre
        self.assertAlmostEqual(P.code_sim("100202", "100301", P.EWC_LEVELS), 1 / 3)   # meme chapitre
        self.assertEqual(P.code_sim("100202", "200139", P.EWC_LEVELS), 0.0)
        self.assertAlmostEqual(P.code_sim("2410", "2411", P.NACE_LEVELS), 2 / 3)      # meme groupe 241
        self.assertAlmostEqual(P.code_sim("2410", "2420", P.NACE_LEVELS), 1 / 3)      # meme division 24
        self.assertEqual(P.code_sim("2410", "2420", P.NACE_LEVELS, hierarchy=False), 0.0)
        self.assertEqual(P.code_sim("", "2420", P.NACE_LEVELS), 0.0)

    def test_normalise_nace(self):
        self.assertEqual(P.normalise_nace("14.13"), "1413")
        self.assertEqual(P.normalise_nace("01.41"), "0141")
        self.assertEqual(P.normalise_nace("abc"), "")
        self.assertEqual(P.normalise_nace(False), "")

    def test_kernel_ranks_documented_receiver_first_and_cites_case(self):
        cfg = P.Config(mode="kernel")
        ranking = P.rank_receivers(CORPUS, "100202", "2410", ["2351", "0141", "4211"], cfg)
        self.assertEqual(ranking[0][0], "2351")   # ex aequo avec 4211 : departage par ordre de code
        value, evidence = P.score(CORPUS, "100202", "2410", "2351", cfg)
        self.assertAlmostEqual(value, 1.0)
        self.assertEqual(evidence[0][1]["label"], "Auteur A (2010)")
        self.assertAlmostEqual(evidence[0][0], 1.0)

    def test_no_relevant_case_gives_no_evidence(self):
        value, evidence = P.score(CORPUS, "040222", "1413", "2351", P.Config(mode="kernel"))
        self.assertEqual((value, evidence), (0.0, []))

    def test_leave_case_out(self):
        value, evidence = P.score(CORPUS, "020399", "1041", "0141", P.Config(mode="kernel"), exclude_case="2")
        self.assertEqual(evidence, [])

    def test_noisy_or_is_bounded_and_counts_a_case_once(self):
        value, _ = P.score(CORPUS, "100202", "2410", "2351")
        self.assertAlmostEqual(value, 1.0)   # deux echanges du cas 1 ne comptent que pour un cas


class TestPrecedentModel(EcoCase):
    def test_library_is_loaded_and_idempotent(self):
        Precedent = self.env["ecosymbio.precedent"]
        self.assertEqual(Precedent.search_count([]), 425)
        self.assertEqual(len(Precedent._corpus()), 199)
        self.assertEqual(Precedent._load_csv(), 0, "recharger ne doit rien dupliquer")
        self.assertEqual(Precedent.search_count([]), 425)

    def test_material_codes_are_filled_but_never_overwritten(self):
        cotton = self.env.ref("ecosymbio_ai.mat_cotton_scrap")
        self.assertEqual(cotton.ewc_code, "040222")
        self.assertFalse(self.env.ref("ecosymbio_ai.mat_pet_virgin").ewc_code, "un produit n'a pas de code dechet")
        cotton.ewc_code = "200111"
        self.env["ecosymbio.precedent"]._post_update()
        self.assertEqual(cotton.ewc_code, "200111")

    def test_engine_uses_precedents_and_cites_cases(self):
        Precedent = self.env["ecosymbio.precedent"].sudo()
        for i, receiver in enumerate(("2410", "2410")):
            Precedent.create({
                "exchange_ref": "T,%d" % i, "case_ref": "T%d" % i, "case_label": "Test et al. (2020)",
                "country": "Testland", "waste": "Ferrous scrap", "ewc": "120101", "donor_nace": "2511",
                "receiver_nace": receiver})
        self.c.ecosymbio_nace_code = "25.11"
        self.b.ecosymbio_nace_code = "24.10"
        self.surplus(partner=self.c, material=self.m_steel, qty=500, min_lot_kg=0)
        self.need(partner=self.b, material=self.m_steel, qty=400, max_distance_km=400)
        self.run_engine()
        match = self.Match.search([])
        self.assertEqual(len(match), 1)
        self.assertIn("precedent", match.available_scores.split(","))
        self.assertGreater(match.score_precedent, 0.5)
        self.assertIn("Test et al. (2020)", match.explanation)

    def test_missing_code_means_criterion_ignored_not_penalised(self):
        self.surplus(), self.need()          # coton -> fibres : partenaires sans NACE
        self.run_engine()
        match = self.Match.search([])
        self.assertNotIn("precedent", match.available_scores.split(","))
        self.assertEqual(match.score_precedent, 0.0)
        self.assertIn("precedents reels", match.explanation.split("Non pris en compte")[-1])

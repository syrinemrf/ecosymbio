from odoo.tests import tagged

from .common import EcoCase

CSV = (
    "external_ref;matiere;quantite;unite;date_debut;date_fin;recurrence;lot_minimum_kg;prix_par_kg;divulgation_max\n"
    "ERP-1;COTTON_SCRAP;2;t;2026-12-01;31/03/2027;mensuel;100;0,5;profil\n"
    "ERP-2;Chutes de laine;300,5;kg;;;;;;\n"
    "ERP-3;INCONNU;10;kg;;;;;;\n"
    "ERP-4;COTTON_SCRAP;-5;kg;;;;;;\n"
    "ERP-5;COTTON_SCRAP;10;kg;2027-02-01;2027-01-01;;;;\n"
)


@tagged("post_install", "-at_install")
class TestListingImport(EcoCase):
    def setUp(self):
        super().setUp()
        self.svc = self.env["ecosymbio.import"]

    def _rows(self, text=CSV, kind="surplus"):
        return self.svc.validate(kind, self.svc.read_csv(text))

    def test_rows_are_validated_one_by_one(self):
        rows = self._rows()
        self.assertEqual([bool(r["errors"]) for r in rows], [False, False, True, True, True])
        first = rows[0]["vals"]
        self.assertEqual((first["quantity"], first["unit"], first["recurrence"], first["max_disclosure"]),
                         (2.0, "t", "monthly", "1"))
        self.assertEqual(first["unit_price"], 0.5)
        self.assertEqual(str(first["date_to"]), "2027-03-31")
        self.assertEqual(rows[1]["vals"]["quantity"], 300.5)
        self.assertIn("Matière inconnue", rows[2]["errors"][0])
        self.assertIn("positive", rows[3]["errors"][0])
        self.assertIn("précède", rows[4]["errors"][0])

    def test_commit_creates_drafts_in_the_callers_company_only(self):
        csv_text = "partner_id;material;quantity\n%s;COTTON_SCRAP;50\n" % self.c.id
        rows = self.svc.commit("surplus", self.a, self._rows(csv_text))
        self.assertEqual(rows[0]["status"], "created")
        rec = rows[0]["record"]
        self.assertEqual((rec.partner_id, rec.state), (self.a, "draft"))

    def test_reimport_is_idempotent_through_external_ref(self):
        self.svc.commit("surplus", self.a, self._rows())
        count = self.Surplus.search_count([("partner_id", "=", self.a.id)])
        again = self.svc.commit("surplus", self.a, self._rows(CSV.replace("2;t", "3;t")))
        self.assertEqual([r["status"] for r in again], ["updated", "updated", "error", "error", "error"])
        self.assertEqual(self.Surplus.search_count([("partner_id", "=", self.a.id)]), count)
        self.assertEqual(self.Surplus.search([("external_ref", "=", "ERP-1")]).quantity, 3.0)

    def test_same_external_ref_in_two_companies_is_allowed(self):
        row = "external_ref;material;quantity\nX-1;COTTON_SCRAP;10\n"
        self.svc.commit("surplus", self.a, self._rows(row))
        res = self.svc.commit("surplus", self.b, self._rows(row))
        self.assertEqual(res[0]["status"], "created")

    def test_duplicate_reference_inside_file_is_rejected(self):
        rows = self._rows("external_ref;material;quantity\nX;COTTON_SCRAP;1\nX;COTTON_SCRAP;2\n")
        self.assertEqual([bool(r["errors"]) for r in rows], [False, True])

    def test_publish_flag_publishes(self):
        rows = self.svc.commit("surplus", self.a, self._rows("material;quantity\nCOTTON_SCRAP;10\n"), publish=True)
        self.assertEqual(rows[0]["record"].state, "active")

    def test_need_columns_and_scope(self):
        text = "material;quantity;max_distance_km;accept_hazardous\nRECYCLED_FIBRE;400;120;oui\n"
        rows = self._rows(text, "need")
        self.assertEqual((rows[0]["vals"]["max_distance_km"], rows[0]["vals"]["accept_hazardous"]), (120.0, True))
        bad = self._rows("material;quantity;unit_price\nRECYCLED_FIBRE;1;3\n", "need")
        self.assertIn("non applicable", bad[0]["errors"][0])

    def test_file_level_errors(self):
        from odoo.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.svc.read_csv("")
        with self.assertRaises(ValidationError):
            self.svc.read_csv("foo;bar\n1;2\n")
        with self.assertRaises(ValidationError):
            self.svc.decode(b"x" * 1_000_001)

    def test_latin1_and_bom_files(self):
        self.assertIn("é", self.svc.decode("matière;é".encode("cp1252")))
        self.assertTrue(self.svc.decode("﻿a;b".encode("utf-8")).startswith("a"))

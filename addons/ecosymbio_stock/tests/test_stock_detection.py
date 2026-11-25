from odoo.addons.ecosymbio_ai.tests.common import EcoCase
from odoo.tests import tagged


@tagged("post_install", "-at_install", "ecosymbio_stock")
class TestStockDetection(EcoCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.partner_id.write({"is_company": True, "ecosymbio_member": True,
                                      "ecosymbio_latitude": 35.76, "ecosymbio_longitude": 10.81})
        cls.detector = cls.env["ecosymbio.stock.detection"]
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.location = cls.warehouse.lot_stock_id
        cls.kg = cls.env.ref("uom.product_uom_kgm")
        cls.ton = cls.env.ref("uom.product_uom_ton")
        cls.product = cls._product("Chutes de coton (stock)", cls.kg, cls.m_cotton, keep=100.0)

    @classmethod
    def _product(cls, name, uom, material, keep=0.0, detect=True):
        tmpl = cls.env["product.template"].create({
            "name": name, "type": "product", "uom_id": uom.id, "uom_po_id": uom.id,
            "ecosymbio_detect_surplus": detect, "ecosymbio_keep_qty": keep})
        material.product_tmpl_id = tmpl
        return tmpl

    def _stock(self, tmpl, qty):
        self.env["stock.quant"]._update_available_quantity(tmpl.product_variant_id, self.location, qty)
        self.env.invalidate_all()   # qty_available est calcule : on oublie la valeur deja lue dans la transaction

    def test_excess_creates_a_draft_never_published(self):
        self._stock(self.product, 350.0)
        res = self.detector.detect()
        self.assertEqual(len(res["created"]), 1)
        surplus = res["created"][0]
        self.assertEqual(surplus.state, "draft")
        self.assertAlmostEqual(surplus.quantity_kg, 250.0)
        self.assertEqual(surplus.partner_id, self.company.partner_id.commercial_partner_id)
        self.assertTrue(surplus.external_ref.startswith("stock:%d" % self.product.id))
        self.assertFalse(surplus.match_ids, "un brouillon ne declenche jamais le moteur")

    def test_detection_is_idempotent_and_updates_the_draft(self):
        self._stock(self.product, 350.0)
        first = self.detector.detect()["created"]
        self._stock(self.product, 50.0)   # stock = 400
        res = self.detector.detect()
        self.assertFalse(res["created"])
        self.assertEqual(res["updated"], first)
        self.assertAlmostEqual(first.quantity_kg, 300.0)
        self.assertEqual(self.Surplus.search_count([("external_ref", "=like", "stock:%d%%" % self.product.id)]), 1)

    def test_published_announcement_is_left_alone(self):
        self._stock(self.product, 350.0)
        surplus = self.detector.detect()["created"]
        surplus.action_publish()
        res = self.detector.detect()
        self.assertFalse(res["created"] or res["updated"])
        self.assertIn("already published", res["skipped"][0][1])
        self.assertAlmostEqual(surplus.quantity_kg, 250.0)

    def test_no_excess_no_announcement(self):
        self._stock(self.product, 80.0)
        res = self.detector.detect()
        self.assertFalse(res["created"])
        self.assertIn("no excess", res["skipped"][0][1])

    def test_product_not_watched_is_ignored(self):
        other = self._product("Chutes d'acier (stock)", self.kg, self.m_steel, keep=0.0, detect=False)
        self._stock(other, 900.0)
        res = self.detector.detect()
        self.assertFalse(res["created"])

    def test_tonnes_are_converted_to_kg(self):
        tmpl = self._product("Chutes de laine (stock)", self.ton, self.env.ref("ecosymbio_ai.mat_wool_scrap"),
                             keep=1.0)
        self._stock(tmpl, 3.0)
        surplus = self.detector.detect()["created"]
        self.assertAlmostEqual(surplus.quantity_kg, 2000.0)

    def test_non_weight_unit_is_skipped_with_reason(self):
        unit = self.env.ref("uom.product_uom_unit")
        tmpl = self._product("Palettes (stock)", unit, self.env.ref("ecosymbio_ai.mat_cardboard"), keep=0.0)
        self._stock(tmpl, 20.0)
        res = self.detector.detect()
        self.assertFalse(res["created"])
        self.assertTrue(any("not a weight unit" in reason for _, reason in res["skipped"]))

    def test_non_member_company_creates_nothing(self):
        self.company.partner_id.ecosymbio_member = False
        self._stock(self.product, 350.0)
        res = self.detector.detect()
        self.assertFalse(res["created"])
        self.assertIn("not an EcoSymbio member", res["skipped"][0][1])

    def test_menu_action_reports(self):
        self._stock(self.product, 350.0)
        action = self.detector.action_detect()
        self.assertEqual(action["tag"], "display_notification")
        self.assertEqual(action["params"]["type"], "success")

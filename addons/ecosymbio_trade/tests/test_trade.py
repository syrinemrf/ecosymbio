from odoo.addons.ecosymbio_ai.tests.common import EcoCase
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install", "ecosymbio_trade")
class TestTrade(EcoCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kg = cls.env.ref("uom.product_uom_kgm")
        cls.tmpl = cls.env["product.template"].create({"name": "Chutes de coton", "uom_id": cls.kg.id,
                                                       "uom_po_id": cls.kg.id, "type": "consu"})
        cls.m_cotton.product_tmpl_id = cls.tmpl

    def _exchange(self, level="2", price=0.10, supplier=None):
        """Echange A (fournisseur) -> B (receveur), niveau de divulgation voulu."""
        self.surplus(partner=supplier, unit_price=price, max_disclosure=level)
        self.need(max_disclosure=level)
        self.run_engine()
        match = self.Match.search([("supplier_id", "=", self.a.id)], limit=1)
        match.sudo()._set_party_state("supplier", "accepted")
        match.sudo()._set_party_state("receiver", "accepted")
        trx = self.env["ecosymbio.transaction"].search([("match_id", "=", match.id)])
        return match, trx

    def _as_company(self, partner):
        company = self.env.company
        company.partner_id = partner
        return company

    def test_supplier_creates_a_sales_quotation(self):
        match, trx = self._exchange()
        self.assertTrue(trx, "l'accord des deux parties cree l'echange")
        self._as_company(self.a)
        action = trx.action_create_sale_order()
        order = trx.sale_order_id
        self.assertEqual(action["res_id"], order.id)
        self.assertEqual(order.partner_id, self.b)
        line = order.order_line
        self.assertAlmostEqual(line.product_uom_qty, trx.quantity_kg)
        self.assertEqual(line.product_uom, self.kg)
        self.assertEqual(line.product_id, self.tmpl.product_variant_id)
        self.assertEqual(order.origin, trx.name)

    def test_creation_is_idempotent(self):
        match, trx = self._exchange()
        self._as_company(self.a)
        trx.action_create_sale_order()
        first = trx.sale_order_id
        trx.action_create_sale_order()
        self.assertEqual(trx.sale_order_id, first)
        self.assertEqual(self.env["sale.order"].search_count([("origin", "=", trx.name)]), 1)

    def test_receiver_creates_a_purchase_order(self):
        match, trx = self._exchange()
        self._as_company(self.b)
        trx.action_create_purchase_order()
        order = trx.purchase_order_id
        self.assertEqual(order.partner_id, self.a)
        self.assertAlmostEqual(order.order_line.product_qty, trx.quantity_kg)

    def test_wrong_side_is_refused(self):
        match, trx = self._exchange()
        self._as_company(self.a)
        with self.assertRaises(UserError):
            trx.action_create_purchase_order()
        self._as_company(self.b)
        with self.assertRaises(UserError):
            trx.action_create_sale_order()

    def test_third_company_is_refused(self):
        match, trx = self._exchange()
        self._as_company(self.c)
        with self.assertRaises(UserError):
            trx.action_create_sale_order()

    def test_identity_must_be_disclosed(self):
        match, trx = self._exchange(level="1")
        self.assertEqual(match.disclosure_level, "1")
        self._as_company(self.a)
        with self.assertRaises(UserError):
            trx.action_create_sale_order()
        self.assertFalse(trx.sale_order_id)

    def test_material_without_product_is_refused(self):
        self.m_cotton.product_tmpl_id = False
        match, trx = self._exchange()
        self._as_company(self.a)
        with self.assertRaises(UserError):
            trx.action_create_sale_order()

    def test_price_is_the_agreed_unit_price(self):
        match, trx = self._exchange(price=0.25)
        self._as_company(self.a)
        trx.action_create_sale_order()
        line = trx.sale_order_id.order_line
        self.assertAlmostEqual(line.price_unit * line.product_uom_qty, trx.price_total, places=4)

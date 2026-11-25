"""Passerelle vers les ventes et les achats d'Odoo.

L'entreprise dont l'instance Odoo est la societe courante transforme un echange EcoSymbio en devis de vente (si elle
est le fournisseur) ou en commande d'achat (si elle est le receveur). Trois garde-fous :
- l'identite de la contrepartie doit etre divulguee au niveau 2 (sinon on ne pourrait pas la nommer sur un document) ;
- la matiere doit etre reliee a un produit, et le produit doit avoir une unite de poids ;
- l'operation est idempotente : un echange donne au plus un devis et une commande.
"""
from odoo import _, fields, models
from odoo.exceptions import UserError

USER_GROUP = "ecosymbio_ai.group_ecosymbio_user"


class Transaction(models.Model):
    _inherit = "ecosymbio.transaction"

    sale_order_id = fields.Many2one("sale.order", string="Sales quotation", copy=False, readonly=True,
                                    groups=USER_GROUP)
    purchase_order_id = fields.Many2one("purchase.order", string="Purchase order", copy=False, readonly=True,
                                        groups=USER_GROUP)

    # ------------------------------------------------------------------ utilitaires

    def _trade_context(self, side_expected):
        """Valide les conditions et retourne (contrepartie, variante de produit, quantite, unite, prix unitaire)."""
        self.ensure_one()
        trx = self.sudo()
        me = self.env.company.partner_id.commercial_partner_id
        side = "supplier" if trx.supplier_id == me else "receiver" if trx.receiver_id == me else None
        if side is None:
            raise UserError(_("Your company is not a party to this exchange."))
        if side != side_expected:
            raise UserError(
                _("Your company is the receiver of this exchange: create a purchase order, not a sales quotation.")
                if side == "receiver" else
                _("Your company is the supplier of this exchange: create a sales quotation, not a purchase order."))
        if trx.state == "cancelled":
            raise UserError(_("A cancelled exchange cannot be invoiced or ordered."))
        if int(trx.match_id.disclosure_level or 0) < 2:
            raise UserError(_("The identity of the other company is not disclosed yet (level 2 required): "
                              "a commercial document cannot be created."))
        tmpl = trx.material_id.product_tmpl_id
        if not tmpl:
            raise UserError(_("The material %s is not linked to a product.", trx.material_id.name))
        kg = self.env.ref("uom.product_uom_kgm")
        if tmpl.uom_id.category_id != kg.category_id:
            raise UserError(_("The product %(p)s is not counted in a weight unit.", p=tmpl.display_name))
        other = trx.receiver_id if side == "supplier" else trx.supplier_id
        unit_price = trx.price_total / trx.quantity_kg if trx.quantity_kg else 0.0
        return other, tmpl.product_variant_id, trx.quantity_kg, kg, unit_price

    def _open(self, record):
        return {"type": "ir.actions.act_window", "res_model": record._name, "res_id": record.id,
                "view_mode": "form", "target": "current"}

    # ------------------------------------------------------------------ actions

    def action_create_sale_order(self):
        self.ensure_one()
        if self.sale_order_id:
            return self._open(self.sale_order_id)
        other, product, qty, kg, unit_price = self._trade_context("supplier")
        trx = self.sudo()
        order = self.env["sale.order"].create({
            "partner_id": other.id,
            "origin": trx.name,
            "note": _("Exchange %(trx)s of the EcoSymbio network (opportunity %(opp)s).",
                      trx=trx.name, opp=trx.match_id.name),
            "order_line": [(0, 0, {
                "product_id": product.id, "product_uom_qty": qty, "product_uom": kg.id, "price_unit": unit_price,
                "name": trx.material_id.name,
            })],
        })
        trx.write({"sale_order_id": order.id})
        trx.message_post(body=_("Sales quotation %s created.", order.name))
        return self._open(order)

    def action_create_purchase_order(self):
        self.ensure_one()
        if self.purchase_order_id:
            return self._open(self.purchase_order_id)
        other, product, qty, kg, unit_price = self._trade_context("receiver")
        trx = self.sudo()
        order = self.env["purchase.order"].create({
            "partner_id": other.id,
            "origin": trx.name,
            "notes": _("Exchange %(trx)s of the EcoSymbio network (opportunity %(opp)s).",
                       trx=trx.name, opp=trx.match_id.name),
            "order_line": [(0, 0, {
                "product_id": product.id, "product_qty": qty, "product_uom": kg.id, "price_unit": unit_price,
                "name": trx.material_id.name,
                "date_planned": trx.date_planned or fields.Date.context_today(self),
            })],
        })
        trx.write({"purchase_order_id": order.id})
        trx.message_post(body=_("Purchase order %s created.", order.name))
        return self._open(order)

"""Detection de surplus a partir du stock Odoo.

Principe de prudence : la detection ne PUBLIE jamais. Elle cree (ou met a jour) une annonce de surplus en
BROUILLON, que l'utilisateur relit, ajuste puis publie lui-meme. Elle ne touche ni aux annonces deja publiees
ni au stock (aucun mouvement n'est cree : l'echange physique n'est pas encore suivi dans le stock).
"""
import logging

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)
REF_PREFIX = "stock:"


class StockDetection(models.AbstractModel):
    _name = "ecosymbio.stock.detection"
    _description = "Surplus detection from stock"

    @api.model
    def _kg_uom(self):
        return self.env.ref("uom.product_uom_kgm")

    @api.model
    def _excess_kg(self, product, keep_qty):
        """Excedent en kg ou (None, raison). Seules les unites de poids sont converties."""
        stock_qty = product.qty_available
        excess = stock_qty - keep_qty
        if excess <= 0:
            return None, _("no excess (stock %(s).2f, to keep %(k).2f)", s=stock_qty, k=keep_qty)
        kg = self._kg_uom()
        if product.uom_id.category_id != kg.category_id:
            return None, _("unit of measure %(u)s is not a weight unit", u=product.uom_id.name)
        return product.uom_id._compute_quantity(excess, kg), None

    @api.model
    def detect(self, company=None):
        """Retourne {created, updated (recordsets d'annonces), skipped (liste de (produit, raison))}."""
        company = company or self.env.company
        partner = company.partner_id.commercial_partner_id
        empty = self.env["ecosymbio.surplus"]
        result = {"created": empty, "updated": empty, "skipped": []}
        if not partner.ecosymbio_member:
            result["skipped"].append((company.name, _("the company is not an EcoSymbio member")))
            return result
        Surplus = self.env["ecosymbio.surplus"].with_company(company)
        templates = self.env["product.template"].with_company(company).search([
            ("ecosymbio_detect_surplus", "=", True), ("ecosymbio_material_ids", "!=", False)])
        for tmpl in templates:
            material = tmpl.ecosymbio_material_ids[:1]
            product = tmpl.product_variant_id.with_company(company)
            excess_kg, reason = self._excess_kg(product, tmpl.ecosymbio_keep_qty)
            if excess_kg is None:
                result["skipped"].append((tmpl.display_name, reason))
                continue
            prefix = "%s%d" % (REF_PREFIX, tmpl.id)
            existing = Surplus.sudo().search([
                ("partner_id", "=", partner.id), ("external_ref", "=like", prefix + "%")], order="id desc")
            live = existing.filtered(lambda s: s.state in ("active", "matched"))
            if live:
                result["skipped"].append((tmpl.display_name, _("an announcement is already published (%s)",
                                                               live[0].reference)))
                continue
            note = _("Detected from stock on %(date)s: %(stock).2f %(uom)s in stock, %(keep).2f to keep.",
                     date=fields.Date.context_today(self), stock=product.qty_available, uom=tmpl.uom_id.name,
                     keep=tmpl.ecosymbio_keep_qty)
            draft = existing.filtered(lambda s: s.state == "draft")[:1]
            if draft:
                draft.write({"quantity": excess_kg, "unit": "kg", "note": note})
                result["updated"] |= draft
                continue
            surplus = Surplus.create({
                "partner_id": partner.id, "material_id": material.id, "quantity": excess_kg, "unit": "kg",
                "external_ref": "%s:%d" % (prefix, len(existing) + 1), "note": note, "state": "draft",
            })
            result["created"] |= surplus
        return result

    @api.model
    def _cron_detect(self):
        for company in self.env["res.company"].search([]):
            self.with_company(company).detect(company)

    @api.model
    def action_detect(self):
        """Action de menu : detecte puis affiche un compte rendu a l'utilisateur."""
        res = self.detect()
        message = _("%(c)d draft(s) created, %(u)d updated, %(s)d product(s) skipped.",
                    c=len(res["created"]), u=len(res["updated"]), s=len(res["skipped"]))
        if res["skipped"]:
            message += "\n" + "\n".join("- %s: %s" % item for item in res["skipped"][:10])
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {
            "title": _("Surplus detection"), "message": message, "sticky": bool(res["skipped"]),
            "type": "success" if res["created"] or res["updated"] else "warning"}}

from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    ecosymbio_detect_surplus = fields.Boolean(
        string="Watch for surplus (EcoSymbio)", copy=False,
        help="When ticked, stock above the quantity to keep is proposed as a draft EcoSymbio surplus. "
             "The product must be linked to an EcoSymbio material.")
    ecosymbio_keep_qty = fields.Float(
        string="Quantity to keep (EcoSymbio)", copy=False,
        help="Stock you want to keep, in the product's unit of measure. Only the excess is proposed.")
    ecosymbio_material_ids = fields.One2many("ecosymbio.material", "product_tmpl_id", string="EcoSymbio materials")

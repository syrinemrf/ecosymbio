from odoo import fields, models


class Material(models.Model):
    _name = "ecosymbio.material"
    _description = "Material (waste, by-product or raw material)"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(index=True)
    category_id = fields.Many2one(
        "ecosymbio.material.category", required=True, ondelete="restrict", index=True
    )
    hazardous = fields.Boolean(string="Hazardous", help="Hazardous materials only match needs that accept them.")
    description = fields.Text()
    product_tmpl_id = fields.Many2one(
        "product.template", string="Linked product", help="Optional link, the core does not depend on stock."
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [("name_cat_uniq", "unique(name, category_id)", "This material already exists in the category.")]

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
    ewc_code = fields.Char(
        string="EWC code", size=6, index=True,
        help="Waste code of the European List of Wastes (6 digits, no spaces). Used by the real-precedents criterion; "
             "leave empty for a product or when the classification is not certain: the criterion is then ignored.")
    description = fields.Text()
    product_tmpl_id = fields.Many2one(
        "product.template", string="Linked product", help="Optional link, the core does not depend on stock."
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [("name_cat_uniq", "unique(name, category_id)", "This material already exists in the category.")]

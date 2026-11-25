from odoo import fields, models


class Material(models.Model):
    _inherit = "ecosymbio.material"

    synonyms = fields.Text(
        string="Synonyms", translate=True,
        help="Other names of the material, one per line (trade names, other languages, spelling variants). "
             "They are used by the qualification assistant.")

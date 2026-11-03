from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class MaterialCompatibility(models.Model):
    _name = "ecosymbio.material.compatibility"
    _description = "Weighted substitutability between two materials"
    _order = "material_from_id, score desc"

    material_from_id = fields.Many2one(
        "ecosymbio.material", string="Offered material", required=True, ondelete="cascade", index=True
    )
    material_to_id = fields.Many2one(
        "ecosymbio.material", string="Needed material", required=True, ondelete="cascade", index=True
    )
    score = fields.Float(required=True, default=1.0, help="Substitutability between 0 and 1.")
    source = fields.Char(help="Origin of the rule: literature, expert, historical exchange...")
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("pair_uniq", "unique(material_from_id, material_to_id)", "This pair is already declared."),
    ]

    @api.constrains("score", "material_from_id", "material_to_id")
    def _check_values(self):
        for rec in self:
            if not 0.0 <= rec.score <= 1.0:
                raise ValidationError(_("The compatibility score must be between 0 and 1."))
            if rec.material_from_id == rec.material_to_id:
                raise ValidationError(_("A material is trivially compatible with itself."))

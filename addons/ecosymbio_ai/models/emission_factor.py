from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

KINDS = [
    ("virgin", "Virgin material replaced (kg CO2e / kg)"),
    ("preparation", "Preparation of the recovered material (kg CO2e / kg)"),
    ("transport", "Transport (kg CO2e / tonne-km)"),
]


class EmissionFactor(models.Model):
    _name = "ecosymbio.emission.factor"
    _description = "Sourced emission factor"
    _order = "kind, name"

    name = fields.Char(required=True)
    kind = fields.Selection(KINDS, required=True, index=True)
    material_id = fields.Many2one(
        "ecosymbio.material", ondelete="cascade", help="Most specific scope (virgin and preparation factors)."
    )
    category_id = fields.Many2one(
        "ecosymbio.material.category", ondelete="cascade", help="Fallback scope: applies to the whole sub-tree."
    )
    low = fields.Float(required=True)
    typical = fields.Float(required=True)
    high = fields.Float(required=True)
    unit_label = fields.Char(compute="_compute_unit_label")
    source = fields.Char(required=True, help="Database or publication the value comes from.")
    version = fields.Char(required=True, help="Version or year of the source, mandatory for ADEME data.")
    url = fields.Char()
    context_note = fields.Char(help="For example: foreign context, applied to Tunisia as an estimate.")
    range_basis = fields.Char(help="Where the low and high bounds come from.")
    proxy = fields.Boolean(
        help="The factor describes a substitute product, not the material itself. Impact figures say so.")
    validated = fields.Boolean(
        help="Checked against the cited source. Impact figures built on unvalidated factors are flagged.",
    )
    active = fields.Boolean(default=True)

    @api.depends("kind")
    def _compute_unit_label(self):
        labels = dict(KINDS)
        for rec in self:
            rec.unit_label = labels.get(rec.kind)

    @api.constrains("low", "typical", "high", "kind", "material_id", "category_id")
    def _check_factor(self):
        for rec in self:
            if not (0.0 <= rec.low <= rec.typical <= rec.high):
                raise ValidationError(_("A factor must satisfy 0 <= low <= typical <= high."))
            if rec.kind in ("virgin", "preparation") and not (rec.material_id or rec.category_id):
                raise ValidationError(_("A virgin or preparation factor needs a material or a category."))

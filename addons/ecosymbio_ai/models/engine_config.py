from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class EngineConfig(models.Model):
    _name = "ecosymbio.engine.config"
    _description = "Matching engine parameters"
    _order = "sequence, id"

    name = fields.Char(required=True, default="Default")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    w_material = fields.Float(string="Weight: material", default=0.315)
    w_quantity = fields.Float(string="Weight: quantity", default=0.225)
    w_distance = fields.Float(string="Weight: distance", default=0.135)
    w_date = fields.Float(string="Weight: date", default=0.09)
    w_eco = fields.Float(string="Weight: impact", default=0.135)
    w_precedent = fields.Float(
        string="Weight: real precedents", default=0.10,
        help="Evidence from documented exchanges (MAESTRI library). Ignored, and the other weights renormalised, "
             "when no documented case is close enough.")
    min_score = fields.Float(string="Minimum final score", default=0.30)
    min_material = fields.Float(
        string="Minimum material compatibility", default=0.30,
        help="Elimination rule: below this value the materials are considered incompatible.",
    )
    default_max_distance_km = fields.Float(
        string="Default maximum distance (km)", default=300.0,
        help="Used when a need does not state its own maximum distance.",
    )
    auto_run = fields.Boolean(string="Run on publication", default=True)

    @api.constrains(
        "w_material", "w_quantity", "w_distance", "w_date", "w_eco", "w_precedent", "min_score", "min_material")
    def _check_weights(self):
        for rec in self:
            weights = [rec.w_material, rec.w_quantity, rec.w_distance, rec.w_date, rec.w_eco, rec.w_precedent]
            if any(w < 0 for w in weights):
                raise ValidationError(_("Weights cannot be negative."))
            if abs(sum(weights) - 1.0) > 0.001:
                raise ValidationError(_("The six weights must sum to 1."))
            if not (0.0 <= rec.min_score <= 1.0 and 0.0 <= rec.min_material <= 1.0):
                raise ValidationError(_("Thresholds must be between 0 and 1."))

    @api.model
    def _get_active(self):
        return self.search([], limit=1) or self.create({})

    def _weights(self):
        self.ensure_one()
        return {
            "material": self.w_material, "quantity": self.w_quantity, "distance": self.w_distance,
            "date": self.w_date, "eco": self.w_eco, "precedent": self.w_precedent,
        }

    def _snapshot(self):
        self.ensure_one()
        return {
            "name": self.name, "weights": self._weights(), "min_score": self.min_score,
            "min_material": self.min_material, "default_max_distance_km": self.default_max_distance_km,
        }

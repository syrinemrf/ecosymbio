from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class Parameter(models.Model):
    _name = "ecosymbio.parameter"
    _description = "Quality parameter"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    unit_label = fields.Char(string="Unit", help="For example %, mg/kg, mm.")

    _sql_constraints = [("code_uniq", "unique(code)", "The parameter code must be unique.")]


class SpecLine(models.Model):
    _name = "ecosymbio.spec.line"
    _description = "Quality specification line"

    parameter_id = fields.Many2one("ecosymbio.parameter", required=True, ondelete="restrict")
    unit_label = fields.Char(related="parameter_id.unit_label")
    surplus_id = fields.Many2one("ecosymbio.surplus", ondelete="cascade", index=True)
    need_id = fields.Many2one("ecosymbio.need", ondelete="cascade", index=True)
    value = fields.Float(help="Measured value (surplus).")
    min_value = fields.Float(help="Lower tolerance (need).")
    max_value = fields.Float(help="Upper tolerance (need).")
    has_min = fields.Boolean(default=False)
    has_max = fields.Boolean(default=False)

    @api.constrains("surplus_id", "need_id")
    def _check_owner(self):
        for rec in self:
            if bool(rec.surplus_id) == bool(rec.need_id):
                raise ValidationError(_("A specification belongs to exactly one surplus or one need."))

    @api.constrains("min_value", "max_value", "has_min", "has_max")
    def _check_bounds(self):
        for rec in self:
            if rec.has_min and rec.has_max and rec.min_value > rec.max_value:
                raise ValidationError(_("The lower tolerance exceeds the upper tolerance."))

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MaterialCategory(models.Model):
    _name = "ecosymbio.material.category"
    _description = "Material category (taxonomy)"
    _parent_name = "parent_id"
    _parent_store = True
    _order = "complete_name"
    _rec_name = "complete_name"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    parent_id = fields.Many2one("ecosymbio.material.category", ondelete="restrict", index=True)
    parent_path = fields.Char(index=True, unaccent=False)
    child_ids = fields.One2many("ecosymbio.material.category", "parent_id")
    complete_name = fields.Char(compute="_compute_complete_name", store=True, recursive=True)
    depth = fields.Integer(compute="_compute_depth", store=True)
    material_ids = fields.One2many("ecosymbio.material", "category_id")
    active = fields.Boolean(default=True)

    _sql_constraints = [("code_uniq", "unique(code)", "The category code must be unique.")]

    @api.depends("name", "parent_id.complete_name")
    def _compute_complete_name(self):
        for cat in self:
            cat.complete_name = (
                f"{cat.parent_id.complete_name} / {cat.name}" if cat.parent_id else cat.name
            )

    @api.depends("parent_path")
    def _compute_depth(self):
        for cat in self:
            cat.depth = (cat.parent_path or "").count("/")

    @api.constrains("parent_id")
    def _check_hierarchy(self):
        if not self._check_recursion():
            raise ValidationError(_("A category cannot be its own ancestor."))

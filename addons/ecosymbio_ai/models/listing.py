from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

UNITS = {"kg": 1.0, "t": 1000.0}
STATES = [
    ("draft", "Draft"),
    ("active", "Published"),
    ("matched", "Committed"),
    ("closed", "Closed"),
    ("cancelled", "Cancelled"),
]
DISCLOSURE = [
    ("0", "Anonymous only"),
    ("1", "Up to sector profile"),
    ("2", "Up to full identity"),
]


class ListingMixin(models.AbstractModel):
    _name = "ecosymbio.listing.mixin"
    _description = "Common fields of surplus and need announcements"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    reference = fields.Char(readonly=True, copy=False, default="/")
    partner_id = fields.Many2one(
        "res.partner", string="Company", required=True, index=True, tracking=True,
        default=lambda self: self.env.user.partner_id.commercial_partner_id,
        domain=[("is_company", "=", True)],
    )
    material_id = fields.Many2one("ecosymbio.material", required=True, index=True, tracking=True, ondelete="restrict")
    category_id = fields.Many2one(related="material_id.category_id", store=True)
    quantity = fields.Float(required=True, tracking=True)
    unit = fields.Selection([("kg", "kg"), ("t", "tonne")], default="kg", required=True)
    quantity_kg = fields.Float(compute="_compute_quantity_kg", store=True)
    date_from = fields.Date(string="Available / needed from")
    date_to = fields.Date(string="Until / deadline")
    recurrence = fields.Selection(
        [("none", "One-off"), ("weekly", "Weekly"), ("monthly", "Monthly"), ("yearly", "Yearly")],
        default="none",
    )
    max_disclosure = fields.Selection(
        DISCLOSURE, string="Maximum disclosure", default="2", required=True,
        help="Highest level of identity disclosure this company accepts for this announcement.",
    )
    state = fields.Selection(STATES, default="draft", required=True, tracking=True, index=True)
    note = fields.Text()
    external_ref = fields.Char(
        string="External reference", index=True, copy=False,
        help="Key of the announcement in the company's own ERP. Re-importing the same reference updates it.",
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("external_ref_uniq", "unique(partner_id, external_ref)",
         "This external reference is already used by the same company."),
    ]

    @api.depends("quantity", "unit")
    def _compute_quantity_kg(self):
        for rec in self:
            rec.quantity_kg = rec.quantity * UNITS.get(rec.unit, 1.0)

    @api.depends("material_id.name", "quantity", "unit", "reference")
    def _compute_name(self):
        for rec in self:
            rec.name = "%s - %s (%g %s)" % (
                rec.reference if rec.reference not in (False, "/") else _("New"),
                rec.material_id.name or "",
                rec.quantity,
                rec.unit or "",
            )

    @api.constrains("quantity", "date_from", "date_to")
    def _check_values(self):
        for rec in self:
            if rec.quantity <= 0:
                raise ValidationError(_("The quantity must be strictly positive."))
            if rec.date_from and rec.date_to and rec.date_from > rec.date_to:
                raise ValidationError(_("The start date is after the end date."))

    _sequence_code = None

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("reference", "/") in (False, "/", None) and self._sequence_code:
                vals["reference"] = self.env["ir.sequence"].sudo().next_by_code(self._sequence_code) or "/"
        records = super().create(vals_list)
        records._after_state_change(creating=True)
        return records

    def write(self, vals):
        before = {rec.id: rec.state for rec in self}
        res = super().write(vals)
        if "state" in vals or any(k in vals for k in ("quantity", "unit", "material_id", "date_from", "date_to")):
            changed = self.filtered(lambda r: before.get(r.id) != r.state or r.state == "active")
            changed._after_state_change()
        return res

    def _after_state_change(self, creating=False):
        """Declenche le moteur a la publication, si la configuration l'autorise."""
        active = self.filtered(lambda r: r.state == "active")
        if not active:
            return
        config = self.env["ecosymbio.engine.config"].sudo()._get_active()
        if config.auto_run and not self.env.context.get("ecosymbio_no_auto_run"):
            self.env["ecosymbio.match.run"].sudo()._run_engine(trigger="publication")

    def action_publish(self):
        self.write({"state": "active"})

    def action_cancel(self):
        self.write({"state": "cancelled"})

    def action_reset_draft(self):
        self.write({"state": "draft"})


class Surplus(models.Model):
    _name = "ecosymbio.surplus"
    _description = "Surplus announcement"
    _inherit = ["ecosymbio.listing.mixin"]
    _sequence_code = "ecosymbio.surplus"

    min_lot_kg = fields.Float(string="Minimum lot (kg)", help="Smallest quantity worth shipping.")
    unit_price = fields.Float(string="Asking price per kg", help="0 means free of charge.")
    spec_line_ids = fields.One2many("ecosymbio.spec.line", "surplus_id", string="Quality")
    match_ids = fields.One2many("ecosymbio.match", "surplus_id")
    available_kg = fields.Float(compute="_compute_available_kg", string="Still available (kg)")

    @api.depends("quantity_kg", "match_ids.state", "match_ids.quantity_kg")
    def _compute_available_kg(self):
        for rec in self:
            committed = sum(m.quantity_kg for m in rec.sudo().match_ids if m.state in ("interested", "agreed"))
            rec.available_kg = max(0.0, rec.quantity_kg - committed)


class Need(models.Model):
    _name = "ecosymbio.need"
    _description = "Need announcement"
    _inherit = ["ecosymbio.listing.mixin"]
    _sequence_code = "ecosymbio.need"

    max_distance_km = fields.Float(string="Maximum distance (km)", help="0 uses the engine default.")
    max_price_per_kg = fields.Float(string="Maximum price per kg", help="0 means no limit.")
    accept_hazardous = fields.Boolean(string="Accepts hazardous materials")
    spec_line_ids = fields.One2many("ecosymbio.spec.line", "need_id", string="Tolerances")
    match_ids = fields.One2many("ecosymbio.match", "need_id")

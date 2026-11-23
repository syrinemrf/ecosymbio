from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

USER_GROUP = "ecosymbio_ai.group_ecosymbio_user"


class Transaction(models.Model):
    _name = "ecosymbio.transaction"
    _description = "Exchange of material between two companies"
    _inherit = ["mail.thread"]
    _order = "create_date desc, id desc"

    name = fields.Char(readonly=True, copy=False, default="/")
    match_id = fields.Many2one("ecosymbio.match", required=True, ondelete="restrict", index=True, groups=USER_GROUP)
    supplier_id = fields.Many2one(
        "res.partner", string="Supplier", related="match_id.supplier_id", store=True, index=True, groups=USER_GROUP)
    receiver_id = fields.Many2one(
        "res.partner", string="Receiver", related="match_id.receiver_id", store=True, index=True, groups=USER_GROUP)
    material_id = fields.Many2one(related="match_id.material_id", store=True)
    quantity_kg = fields.Float(string="Quantity (kg)", required=True)
    price_total = fields.Float(string="Agreed value")
    distance_km = fields.Float(groups=USER_GROUP)
    state = fields.Selection(
        [("planned", "Planned"), ("done", "Completed"), ("cancelled", "Cancelled")],
        default="planned", required=True, tracking=True, index=True,
    )
    date_planned = fields.Date(default=fields.Date.context_today)
    date_done = fields.Date(readonly=True)
    co2_low = fields.Float(string="CO2e avoided, low (kg)")
    co2_typical = fields.Float(string="CO2e avoided, typical (kg)")
    co2_high = fields.Float(string="CO2e avoided, high (kg)")
    co2_validated = fields.Boolean(string="Factors validated")
    supplier_confirmed = fields.Boolean(groups=USER_GROUP, copy=False)
    receiver_confirmed = fields.Boolean(groups=USER_GROUP, copy=False)
    my_side = fields.Selection([("supplier", "Supplier"), ("receiver", "Receiver")], compute="_compute_viewpoint")
    my_confirmed = fields.Boolean(compute="_compute_viewpoint")
    their_confirmed = fields.Boolean(compute="_compute_viewpoint")
    counterpart_label = fields.Char(compute="_compute_viewpoint")
    waste_avoided_kg = fields.Float(compute="_compute_realised", store=True)
    value_recovered = fields.Float(compute="_compute_realised", store=True)
    co2_realised = fields.Float(
        string="CO2e avoided, realised (kg)", compute="_compute_realised", store=True,
        help="Typical estimate of the avoided emissions, counted only once the exchange is completed.")

    _sql_constraints = [("match_uniq", "unique(match_id)", "An opportunity gives at most one exchange.")]

    @api.depends("state", "quantity_kg", "price_total", "co2_typical")
    def _compute_realised(self):
        for rec in self:
            done = rec.state == "done"
            rec.waste_avoided_kg = rec.quantity_kg if done else 0.0
            rec.value_recovered = rec.price_total if done else 0.0
            rec.co2_realised = rec.co2_typical if done else 0.0

    @api.depends_context("uid")
    @api.depends("state", "match_id")
    def _compute_viewpoint(self):
        for rec in self:
            match = rec.sudo().match_id.with_env(rec.env)  # le niveau de divulgation s'applique a l'utilisateur
            side = match._user_side()
            s = rec.sudo()
            rec.my_side = side or False
            mine = {"supplier": s.supplier_confirmed, "receiver": s.receiver_confirmed}
            theirs = {"supplier": s.receiver_confirmed, "receiver": s.supplier_confirmed}
            rec.my_confirmed = mine.get(side, False)
            rec.their_confirmed = theirs.get(side, False)
            rec.counterpart_label = match.counterpart_label

    def action_confirm(self):
        """Confirmation par l'entreprise connectee ; l'echange est realise quand les deux ont confirme."""
        self.check_access_rule("read")
        for rec in self:
            side = rec.sudo().match_id.with_env(rec.env)._user_side()
            if not side:
                raise AccessError(_("Only the companies involved can confirm an exchange."))
            if rec.sudo().state != "planned":
                raise UserError(_("Only a planned exchange can be confirmed."))
            s = rec.sudo()
            s.write({"%s_confirmed" % side: True})
            if s.supplier_confirmed and s.receiver_confirmed:
                s.action_done()
        return True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") in ("/", False):
                vals["name"] = self.env["ir.sequence"].sudo().next_by_code("ecosymbio.transaction") or "/"
        return super().create(vals_list)

    def action_done(self):
        for rec in self:
            if rec.state != "planned":
                raise UserError(_("Only a planned exchange can be completed."))
        self.write({"state": "done", "date_done": fields.Date.context_today(self)})
        for rec in self:
            self.env["ecosymbio.notification"].exchange_completed(rec)

    def action_cancel(self):
        for rec in self:
            if rec.state == "done":
                raise UserError(_("A completed exchange cannot be cancelled."))
        self.write({"state": "cancelled"})

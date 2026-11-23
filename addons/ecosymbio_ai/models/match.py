import json

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..tools import scoring, sensitivity

PARTY_STATES = [
    ("pending", "No answer"),
    ("interested", "Interested"),
    ("accepted", "Accepted"),
    ("refused", "Refused"),
]
MATCH_STATES = [
    ("proposed", "Proposed"),
    ("interested", "Interest expressed"),
    ("agreed", "Agreed"),
    ("refused", "Refused"),
    ("expired", "Expired"),
]
USER_GROUP = "ecosymbio_ai.group_ecosymbio_user"
SECTOR_NAMES = {
    "textile": "textile", "agrifood": "agroalimentaire", "construction": "construction",
    "chemicals": "chimie et plastiques", "metal": "metallurgie", "wood_paper": "bois, papier et carton",
    "energy": "énergie et eau", "services": "services", "other": "autre",
}


class Match(models.Model):
    _name = "ecosymbio.match"
    _description = "Opportunity (match between a surplus and a need)"
    _inherit = ["mail.thread"]
    _order = "final_score desc, id"

    name = fields.Char(compute="_compute_name", store=True)
    # Champs d'identite : reserves aux groupes internes (le portail lit les champs calcules plus bas).
    surplus_id = fields.Many2one("ecosymbio.surplus", required=True, ondelete="cascade", index=True, groups=USER_GROUP)
    need_id = fields.Many2one("ecosymbio.need", required=True, ondelete="cascade", index=True, groups=USER_GROUP)
    supplier_id = fields.Many2one(
        "res.partner", string="Supplier", related="surplus_id.partner_id.commercial_partner_id", store=True,
        index=True, groups=USER_GROUP)
    receiver_id = fields.Many2one(
        "res.partner", string="Receiver", related="need_id.partner_id.commercial_partner_id", store=True,
        index=True, groups=USER_GROUP)
    run_id = fields.Many2one("ecosymbio.match.run", ondelete="set null", groups=USER_GROUP)
    distance_km = fields.Float(groups=USER_GROUP)

    material_id = fields.Many2one(related="surplus_id.material_id", string="Offered material", store=True)
    need_material_id = fields.Many2one(related="need_id.material_id", string="Needed material", store=True)
    quantity_kg = fields.Float(string="Quantity (kg)")
    distance_band = fields.Char(compute="_compute_distance_band")
    supplier_sector = fields.Selection(
        related="surplus_id.partner_id.ecosymbio_sector", store=True, string="Supplier sector")

    score_material = fields.Float()
    score_quantity = fields.Float()
    score_distance = fields.Float()
    score_date = fields.Float()
    score_eco = fields.Float()
    score_precedent = fields.Float(string="Score: real precedents")
    available_scores = fields.Char(help="Scores actually used in the final score.")
    final_score = fields.Float(index=True)
    explanation = fields.Text(readonly=True)
    robustness_share = fields.Float(
        string="Robustness to weights", compute="_compute_robustness", digits=(4, 2),
        help="Share of random weight variations (each weight x0.7 to x1.3) that leave the decision "
             "(score above the threshold, or not) unchanged.")
    robustness_low = fields.Float(compute="_compute_robustness", digits=(4, 2))
    robustness_high = fields.Float(compute="_compute_robustness", digits=(4, 2))

    co2_low = fields.Float(string="CO2e avoided, low (kg)")
    co2_typical = fields.Float(string="CO2e avoided, typical (kg)")
    co2_high = fields.Float(string="CO2e avoided, high (kg)")
    co2_validated = fields.Boolean(string="Factors validated")

    state = fields.Selection(MATCH_STATES, default="proposed", required=True, index=True, tracking=True)
    supplier_state = fields.Selection(PARTY_STATES, default="pending", required=True, groups=USER_GROUP)
    receiver_state = fields.Selection(PARTY_STATES, default="pending", required=True, groups=USER_GROUP)
    disclosure_level = fields.Selection(
        [("0", "Anonymous"), ("1", "Profile"), ("2", "Identity")],
        compute="_compute_disclosure_level", store=True,
    )
    transaction_ids = fields.One2many("ecosymbio.transaction", "match_id", groups=USER_GROUP)

    # Vue de l'utilisateur courant : respecte le niveau de divulgation
    my_side = fields.Selection([("supplier", "Supplier"), ("receiver", "Receiver")], compute="_compute_viewpoint")
    my_state = fields.Selection(PARTY_STATES, compute="_compute_viewpoint")
    their_state = fields.Selection(PARTY_STATES, compute="_compute_viewpoint")
    counterpart_label = fields.Char(compute="_compute_counterpart")
    counterpart_name = fields.Char(compute="_compute_counterpart")
    counterpart_contact = fields.Char(compute="_compute_counterpart")

    _sql_constraints = [
        ("pair_uniq", "unique(surplus_id, need_id)", "This surplus and this need are already matched."),
    ]

    # ---------------------------------------------------------------- computes

    @api.depends("final_score", "available_scores", "run_id")
    def _compute_robustness(self):
        """Sensibilite de la decision aux poids, avec la configuration FIGEE du calcul (rejouable)."""
        for rec in self:
            rec.robustness_share = rec.robustness_low = rec.robustness_high = 0.0
            if not rec.available_scores:
                continue
            snap = {}
            if rec.sudo().run_id.config_snapshot:
                try:
                    snap = json.loads(rec.sudo().run_id.config_snapshot)
                except ValueError:
                    snap = {}
            weights = snap.get("weights")
            if not weights:
                config = self.env["ecosymbio.engine.config"].sudo().search([], limit=1)
                weights, threshold = config._weights(), config.min_score
            else:
                threshold = snap.get("min_score", 0.3)
            used = rec.available_scores.split(",")
            scores = {k: (getattr(rec, "score_" + k) if k in used else None) for k in scoring.SCORE_KEYS}
            res = sensitivity.pair_robustness(scores, weights, threshold, seed=rec.id or 0)
            rec.robustness_share, rec.robustness_low, rec.robustness_high = res["stable_share"], res["low"], res["high"]

    @api.depends("surplus_id", "need_id")
    def _compute_name(self):
        for rec in self.sudo():
            rec.name = "OPP/%s" % rec.id if rec.id else "OPP"

    @api.depends("distance_km")
    def _compute_distance_band(self):
        for rec in self:
            km = rec.sudo().distance_km  # champ reserve aux internes : seule la tranche est exposee
            rec.distance_band = scoring.distance_band(km) if km else "distance inconnue"

    @api.depends("state", "surplus_id.max_disclosure", "need_id.max_disclosure")
    def _compute_disclosure_level(self):
        for rec in self.sudo():
            base = {"interested": 1, "agreed": 2}.get(rec.state, 0)
            cap = min(int(rec.surplus_id.max_disclosure or 2), int(rec.need_id.max_disclosure or 2))
            rec.disclosure_level = str(min(base, cap))

    def _user_side(self):
        """Cote (fournisseur/receveur) de l'utilisateur courant, selon son entreprise."""
        self.ensure_one()
        me = self.env.user.partner_id.commercial_partner_id
        rec = self.sudo()
        if rec.supplier_id == me:
            return "supplier"
        if rec.receiver_id == me:
            return "receiver"
        return False

    @api.depends_context("uid")
    def _compute_viewpoint(self):
        for rec in self:
            side = rec._user_side()
            s = rec.sudo()
            rec.my_side = side or False
            mine = {"supplier": s.supplier_state, "receiver": s.receiver_state}
            theirs = {"supplier": s.receiver_state, "receiver": s.supplier_state}
            rec.my_state = mine.get(side, False)
            rec.their_state = theirs.get(side, False)

    @api.depends_context("uid")
    @api.depends("state", "disclosure_level")
    def _compute_counterpart(self):
        internal = self.env.user.has_group(USER_GROUP)
        for rec in self:
            s = rec.sudo()
            if internal and not rec._user_side():
                rec.counterpart_label = "%s -> %s" % (s.supplier_id.name, s.receiver_id.name)
                rec.counterpart_name = rec.counterpart_label
                rec.counterpart_contact = False
                continue
            side = rec._user_side()
            other = s.receiver_id if side == "supplier" else s.supplier_id
            level = int(s.disclosure_level or 0)
            sector = SECTOR_NAMES.get(other.ecosymbio_sector, "secteur non précisé")
            if level == 0:
                rec.counterpart_label = "Entreprise du secteur %s (anonyme)" % sector
                rec.counterpart_name = False
                rec.counterpart_contact = False
            elif level == 1:
                bits = [other.ecosymbio_activity or sector]
                if other.ecosymbio_governorate:
                    bits.append(other.ecosymbio_governorate)
                bits.append("vérifiée" if other.ecosymbio_verified else "non vérifiée")
                rec.counterpart_label = " - ".join(bits)
                rec.counterpart_name = False
                rec.counterpart_contact = False
            else:
                rec.counterpart_name = other.name
                rec.counterpart_label = other.name
                rec.counterpart_contact = " - ".join(filter(None, [other.email, other.phone])) or False

    # ---------------------------------------------------------------- workflow

    def action_respond(self, decision):
        """Reponse de l'entreprise connectee (interessee, d'accord ou refus)."""
        if decision not in ("interested", "accepted", "refused"):
            raise UserError(_("Unknown decision."))
        self.check_access_rule("read")
        for match in self:
            side = match._user_side()
            if not side:
                raise AccessError(_("Only the companies involved can answer an opportunity."))
            match.sudo()._set_party_state(side, decision)
        return True

    def action_manager_set(self, side, decision):
        """Reservee aux gestionnaires : saisie d'une reponse au nom d'une partie (demo, support)."""
        if not self.env.user.has_group("ecosymbio_ai.group_ecosymbio_manager"):
            raise AccessError(_("Only EcoSymbio managers can answer on behalf of a company."))
        if side not in ("supplier", "receiver"):
            raise UserError(_("Unknown side."))
        for match in self.sudo():
            match._set_party_state(side, decision)
        return True

    def _set_party_state(self, side, decision):
        self.ensure_one()
        if self.state in ("refused", "expired"):
            raise UserError(_("This opportunity is closed."))
        field = "%s_state" % side
        current = self[field]
        allowed = {
            "pending": ("interested", "accepted", "refused"),
            "interested": ("accepted", "refused"),
            "accepted": ("refused",),
            "refused": (),
        }
        if decision not in allowed[current]:
            raise UserError(_("This answer is not allowed from the current status."))
        if decision == "refused" and self.sudo().transaction_ids.filtered(lambda t: t.state == "done"):
            raise UserError(_("An exchange already took place."))
        self.write({field: decision})
        self._refresh_state()
        self.env["ecosymbio.notification"].party_answered(self, side, decision)

    def _refresh_state(self):
        for rec in self:
            states = {rec.supplier_state, rec.receiver_state}
            if "refused" in states:
                new = "refused"
            elif states == {"accepted"}:
                new = "agreed"
            elif states & {"interested", "accepted"}:
                new = "interested"
            else:
                new = "proposed"
            if new != rec.state:
                rec.write({"state": new})
                if new == "agreed":
                    rec._create_transaction()
                    self.env["ecosymbio.notification"].agreement_reached(rec)
                if new == "refused":
                    rec.transaction_ids.filtered(lambda t: t.state == "planned").write({"state": "cancelled"})

    def _create_transaction(self):
        self.ensure_one()
        if self.transaction_ids:
            return self.transaction_ids
        return self.env["ecosymbio.transaction"].sudo().create({
            "match_id": self.id,
            "quantity_kg": self.quantity_kg,
            "price_total": self.quantity_kg * self.surplus_id.unit_price,
            "distance_km": self.distance_km,
            "co2_low": self.co2_low, "co2_typical": self.co2_typical, "co2_high": self.co2_high,
            "co2_validated": self.co2_validated,
        })

    def _notify_created(self):
        for rec in self:
            body = _("New opportunity (score %.2f) for %.0f kg.") % (rec.final_score, rec.quantity_kg)
            rec.surplus_id.message_post(body=body, subtype_xmlid="mail.mt_note")
            rec.need_id.message_post(body=body, subtype_xmlid="mail.mt_note")
            self.env["ecosymbio.notification"].match_created(rec)

from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

COMPANIES = [
    # key, name, sector, activity, nace, governorate, lat, lon
    ("textilepro", "TextilePro", "textile", "Confection de vêtements", "14.13", "Monastir", 35.7643, 10.8113),
    ("greenbuild", "GreenBuild", "construction", "Isolants biosources", "23.99", "Sousse", 35.8256, 10.6370),
    ("plastitun", "PlastiTun", "chemicals", "Transformation de plastiques", "22.29", "Sfax", 34.7406, 10.7603),
    ("agrinabeul", "AgriNabeul", "agrifood", "Huilerie", "10.41", "Nabeul", 36.4561, 10.7376),
    ("elevagecap", "ElevageCap", "agrifood", "Elevage bovin", "01.41", "Beja", 36.7256, 9.1817),
    ("boiscap", "BoisCap", "wood_paper", "Menuiserie industrielle", "16.23", "Bizerte", 37.2744, 9.8739),
    ("metalsud", "MetalSud", "metal", "Chaudronnerie", "25.11", "Gabes", 33.8815, 10.0982),
]


class Demo(models.AbstractModel):
    """Jeu de demonstration : entreprises fictives et annonces coherentes avec le scenario de soutenance."""

    _name = "ecosymbio.demo"
    _description = "EcoSymbio demonstration dataset"

    @api.model
    def action_load_demo(self):
        if not self.env.user.has_group("ecosymbio_ai.group_ecosymbio_admin"):
            raise AccessError(_("Only EcoSymbio administrators can load the demonstration dataset."))
        self.sudo()._load_demo(with_users=True)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("EcoSymbio"), "type": "success", "sticky": True,
                       "message": _("Demonstration dataset loaded. Portal accounts: <key>@demo.ecosymbio / "
                                    "demo-<key> (e.g. textilepro@demo.ecosymbio / demo-textilepro). "
                                    "Delete them before any real use.")},
        }

    @api.model
    def _ref(self, xmlid):
        return self.env.ref("ecosymbio_ai." + xmlid)

    @api.model
    def _load_demo(self, with_users=False):
        """Idempotent : les entreprises sont retrouvees par nom, les annonces par reference de note."""
        self = self.with_context(ecosymbio_no_mail=True)  # la demonstration n'envoie aucun e-mail
        Partner = self.env["res.partner"].sudo()
        partners = {}
        for key, name, sector, activity, nace, gov, lat, lon in COMPANIES:
            partner = Partner.search([("name", "=", name), ("is_company", "=", True)], limit=1)
            vals = {
                "name": name, "is_company": True, "ecosymbio_member": True, "ecosymbio_verified": key != "metalsud",
                "ecosymbio_sector": sector, "ecosymbio_activity": activity, "ecosymbio_nace_code": nace,
                "ecosymbio_governorate": gov, "ecosymbio_latitude": lat, "ecosymbio_longitude": lon,
                "country_id": self.env.ref("base.tn").id, "email": "contact@%s.example" % key,
            }
            if partner:
                partner.write(vals)
            else:
                partner = Partner.create(vals)
            partners[key] = partner
        if with_users:
            self._create_portal_users(partners)

        today = fields.Date.context_today(self)
        def d(days):
            return today + timedelta(days=days)

        def mat(code):
            return self._ref("mat_" + code).id

        Surplus = self.env["ecosymbio.surplus"].sudo().with_context(ecosymbio_no_auto_run=True)
        Need = self.env["ecosymbio.need"].sudo().with_context(ecosymbio_no_auto_run=True)
        specs = [
            (Surplus, "demo-1", dict(partner_id=partners["textilepro"].id, material_id=mat("cotton_scrap"),
                                      quantity=500, date_from=d(0), date_to=d(90), min_lot_kg=100, unit_price=0.10)),
            (Need, "demo-2", dict(partner_id=partners["greenbuild"].id, material_id=mat("recycled_fibre"),
                                   quantity=400, date_from=d(7), date_to=d(60), max_distance_km=150,
                                   max_price_per_kg=0.30)),
            (Surplus, "demo-3", dict(partner_id=partners["plastitun"].id, material_id=mat("pet_flakes"),
                                      quantity=2, unit="t", date_from=d(0), date_to=d(120), min_lot_kg=500,
                                      unit_price=0.25)),
            (Need, "demo-4", dict(partner_id=partners["metalsud"].id, material_id=mat("pet_virgin"),
                                   quantity=1500, date_from=d(10), date_to=d(90), max_distance_km=400)),
            (Surplus, "demo-5", dict(partner_id=partners["agrinabeul"].id, material_id=mat("olive_pomace"),
                                      quantity=5, unit="t", date_from=d(0), date_to=d(45), unit_price=0.0)),
            (Need, "demo-6", dict(partner_id=partners["elevagecap"].id, material_id=mat("animal_feed"),
                                   quantity=3000, date_from=d(0), date_to=d(60), max_distance_km=300)),
            (Surplus, "demo-7", dict(partner_id=partners["boiscap"].id, material_id=mat("wood_offcuts"),
                                      quantity=800, date_from=d(0), date_to=d(180), unit_price=0.05)),
            (Need, "demo-8", dict(partner_id=partners["greenbuild"].id, material_id=mat("wood_chips"),
                                   quantity=600, date_from=d(0), date_to=d(100), max_distance_km=250)),
        ]
        created = self.env["ecosymbio.surplus"].sudo()
        created_n = self.env["ecosymbio.need"].sudo()
        for model, tag, vals in specs:
            rec = model.search([("note", "=", tag)], limit=1)
            if not rec:
                rec = model.create(dict(vals, note=tag, state="active"))
            else:
                rec.write(vals)  # les annonces de demo reviennent a leur definition de reference
            if model._name == "ecosymbio.surplus":
                created |= rec
            else:
                created_n |= rec
        self.env["ecosymbio.match.run"].sudo()._run_engine(trigger="manual")
        self._settle_demo_history(created, today)
        return True

    @api.model
    def _settle_demo_history(self, surpluses, today):
        """Deux echanges deja realises, pour que le tableau de bord ne soit pas vide en demonstration.

        Ils suivent le vrai parcours (accord des deux parties puis realisation) ; seule la date de
        realisation est reculee. Ce sont des donnees fictives, comme toute la demonstration.
        """
        history = {"demo-5": 70, "demo-7": 35}  # annonce -> il y a combien de jours l'echange a eu lieu
        Match = self.env["ecosymbio.match"].sudo()
        for tag, days_ago in history.items():
            surplus = surpluses.filtered(lambda r, t=tag: r.note == t)
            match = Match.search([("surplus_id", "in", surplus.ids), ("state", "in", ("proposed", "interested"))],
                                 order="final_score desc", limit=1)
            if not match:
                continue
            match._set_party_state("supplier", "accepted")
            match._set_party_state("receiver", "accepted")
            trx = match.transaction_ids
            if trx and trx.state == "planned":
                trx.action_done()
                trx.date_done = today - timedelta(days=days_ago)

    @api.model
    def _create_portal_users(self, partners):
        Users = self.env["res.users"].sudo().with_context(no_reset_password=True)
        portal = self.env.ref("base.group_portal")
        # Interface en francais si la langue est installee (Parametres > Langues) ; sinon la langue par defaut.
        french = self.env["res.lang"].sudo().search([("code", "=", "fr_FR"), ("active", "=", True)], limit=1)
        for key, partner in partners.items():
            login = "%s@demo.ecosymbio" % key
            if Users.search([("login", "=", login)], limit=1):
                continue
            Users.create({
                "name": "%s (demo)" % partner.name, "login": login, "password": "demo-%s" % key,
                "groups_id": [(6, 0, [portal.id])], "company_id": self.env.company.id,
                "partner_id": self._contact_for(partner).id,
                **({"lang": french.code} if french else {}),
            })

    @api.model
    def _contact_for(self, partner):
        Partner = self.env["res.partner"].sudo()
        contact = Partner.search([("parent_id", "=", partner.id), ("type", "=", "contact")], limit=1)
        return contact or Partner.create(
            {"name": "Contact %s" % partner.name, "parent_id": partner.id, "type": "contact"})

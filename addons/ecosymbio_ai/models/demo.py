from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from ..tools import scoring

COMPANIES = [
    # key, name, sector, activity, nace, governorate, lat, lon
    ("textilepro", "TextilePro", "textile", "Confection de vêtements", "14.13", "Monastir", 35.7643, 10.8113),
    ("greenbuild", "GreenBuild", "construction", "Isolants biosources", "23.99", "Sousse", 35.8256, 10.6370),
    ("plastitun", "PlastiTun", "chemicals", "Transformation de plastiques", "22.29", "Sfax", 34.7406, 10.7603),
    ("agrinabeul", "AgriNabeul", "agrifood", "Huilerie", "10.41", "Nabeul", 36.4561, 10.7376),
    ("elevagecap", "ElevageCap", "agrifood", "Elevage bovin", "01.41", "Beja", 36.7256, 9.1817),
    ("boiscap", "BoisCap", "wood_paper", "Menuiserie industrielle", "16.23", "Bizerte", 37.2744, 9.8739),
    ("metalsud", "MetalSud", "metal", "Chaudronnerie", "25.11", "Gabes", 33.8815, 10.0982),
    # Ajout v0.8 : un reseau plus dense, pour que la resilience et les tableaux de bord aient du sens.
    # Entreprises FICTIVES ; seules les coordonnees (centre des villes) sont reelles.
    ("confmahdia", "ConfecMahdia", "textile", "Confection de linge de maison", "13.92", "Mahdia", 35.5047, 11.0622),
    ("emballsud", "EmballSud", "chemicals", "Fabrication d'emballages plastiques", "22.22", "Sfax", 34.7230, 10.7230),
    ("demosahel", "DemoSahel", "construction", "Démolition et terrassement", "43.11", "Sousse", 35.8000, 10.5800),
    ("betoncap", "BetonCap", "construction", "Fabrication de béton prêt à l'emploi", "23.63", "Nabeul",
     36.4300, 10.6800),
    ("chantiertunis", "ChantierTunis", "construction", "Travaux de démolition", "43.11", "Tunis",
     36.8065, 10.1815),
    ("alucap", "AluCap", "metal", "Menuiserie aluminium", "25.12", "Ben Arous", 36.7531, 10.2189),
    ("fonderiezag", "FonderieZag", "metal", "Fonderie d'aluminium", "24.53", "Zaghouan", 36.4029, 10.1429),
    ("logisahel", "LogiSahel", "services", "Plateforme logistique", "52.10", "Sousse", 35.7700, 10.6200),
    ("cartokairouan", "CartoKairouan", "wood_paper", "Fabrication de carton ondulé", "17.21", "Kairouan",
     35.6781, 10.0963),
    ("boissonscap", "BoissonsCap", "agrifood", "Embouteillage de boissons", "11.07", "Nabeul", 36.4700, 10.7500),
    ("verreriebiz", "VerrerieBiz", "construction", "Fabrication de verre creux", "23.13", "Bizerte", 37.1537, 9.7869),
    ("hotelsham", "HotelsHam", "services", "Hôtellerie et restauration", "55.10", "Nabeul", 36.4000, 10.6167),
    ("biocarb", "BioCarb", "energy", "Production de biocarburant", "20.59", "Ben Arous", 36.7300, 10.2500),
]

# Historique fictif de 12 mois : flux recurrents (fournisseur, matiere offerte, preneur, matiere recue,
# kg par livraison, mois concernes (0 = mois en cours), prix au kg). Chaque echange suit le vrai parcours
# (moteur, accord des deux parties, realisation) ; seules ses dates sont reculees. Les mois sont comptes en
# arriere depuis le mois courant.
ALL_MONTHS = tuple(range(0, 12))  # 0 = mois en cours
HISTORY = [
    ("tex", "textilepro", "cotton_scrap", "greenbuild", "recycled_fibre", 380, ALL_MONTHS, 0.10),
    ("mah", "confmahdia", "mixed_fabric", "greenbuild", "recycled_fibre", 250, (1, 3, 5, 7, 9, 11), 0.08),
    ("pet", "plastitun", "pet_flakes", "emballsud", "pet_virgin", 1800, tuple(range(1, 12)), 0.25),
    ("bet", "demosahel", "concrete_rubble", "betoncap", "crushed_aggregate", 12000, tuple(range(0, 10)), 0.0),
    ("alu", "alucap", "aluminium_scrap", "fonderiezag", "aluminium_scrap", 900, ALL_MONTHS, 1.20),
    ("car", "logisahel", "cardboard", "cartokairouan", "cardboard", 2500, ALL_MONTHS, 0.05),
    ("ca2", "textilepro", "cardboard", "cartokairouan", "cardboard", 600, (0, 2, 4, 6, 8, 10), 0.05),
    ("ver", "boissonscap", "glass_cullet", "verreriebiz", "glass_cullet", 3000, ALL_MONTHS, 0.03),
    ("boi", "boiscap", "wood_offcuts", "greenbuild", "wood_chips", 700, (0, 1, 2, 4, 5, 7, 8, 10), 0.05),
    ("oli", "agrinabeul", "olive_pomace", "elevagecap", "animal_feed", 4000, "olive_season", 0.0),
    ("hui", "hotelsham", "used_oil", "biocarb", "used_oil", 800, ALL_MONTHS, 0.40),
]
OLIVE_MONTHS = (11, 12, 1, 2, 3)
# Propositions refusees (un reseau reel ne dit pas oui a tout) : meme format, le preneur refuse apres examen.
REFUSALS = [
    ("rmah", "confmahdia", "mixed_fabric", "greenbuild", "recycled_fibre", 250, (2, 6, 10), 0.08),
    ("rhui", "hotelsham", "used_oil", "biocarb", "used_oil", 400, (4, 9), 0.60),
]  # campagne oleicole tunisienne : novembre a mars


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
            # Situations a illustrer dans le tableau de bord (v0.8)
            (Surplus, "demo-9", dict(partner_id=partners["chantiertunis"].id, material_id=mat("concrete_rubble"),
                                      quantity=20, unit="t", date_from=d(0), date_to=d(120), unit_price=0.0)),
            (Need, "demo-10", dict(partner_id=partners["betoncap"].id, material_id=mat("crushed_aggregate"),
                                    quantity=15, unit="t", date_from=d(0), date_to=d(90), max_distance_km=150)),
            (Surplus, "demo-11", dict(partner_id=partners["hotelsham"].id, material_id=mat("glass_cullet"),
                                       quantity=2.5, unit="t", date_from=d(0), date_to=d(60), unit_price=0.02)),
            (Need, "demo-12", dict(partner_id=partners["verreriebiz"].id, material_id=mat("glass_cullet"),
                                    quantity=4, unit="t", date_from=d(0), date_to=d(90), max_distance_km=200)),
            (Need, "demo-13", dict(partner_id=partners["fonderiezag"].id, material_id=mat("aluminium_scrap"),
                                    quantity=1.5, unit="t", date_from=d(0), date_to=d(60), max_distance_km=120)),
            (Surplus, "demo-14", dict(partner_id=partners["emballsud"].id, material_id=mat("solvent_waste"),
                                       quantity=600, date_from=d(-10), date_to=d(25), unit_price=0.0)),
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
        self._build_history(partners, today)
        self.env["ecosymbio.match.run"].sudo()._run_engine(trigger="manual")
        self._settle_demo_history(created, today)
        self._age_demo_opportunities(created, created_n)
        return True

    # ------------------------------------------------------------ historique de 12 mois (v0.8)

    @api.model
    def _history_months(self, months, today):
        if months == "olive_season":
            months = tuple(k for k in ALL_MONTHS if (today - relativedelta(months=k)).month in OLIVE_MONTHS)
        return months

    @api.model
    def _exchange_now(self, surplus, need, ctx=None, agree=True):
        """Cree l'opportunite par le vrai moteur (scores, explication, CO2), puis l'accord des deux parties."""
        Run = self.env["ecosymbio.match.run"].sudo()
        config = self.env["ecosymbio.engine.config"].sudo()._get_active()
        ctx = ctx or Run._build_context(config)
        result = Run._evaluate_pair(surplus, need, ctx)
        if result.get("reason"):
            return None
        weights = config._weights()
        final, used = scoring.combine(result["scores"], weights)
        result.update(final=final, used=used)
        qty = min(surplus.quantity_kg, need.quantity_kg)
        match = self.env["ecosymbio.match"].sudo().create(
            Run._match_values(surplus, need, result, qty, Run.browse(), weights))
        if agree:
            match._set_party_state("supplier", "accepted")
            match._set_party_state("receiver", "accepted")
        return match

    @api.model
    def _refuse_now(self, surplus, need, ctx):
        match = self._exchange_now(surplus, need, ctx, agree=False)
        if match:
            match._set_party_state("supplier", "interested")
            match._set_party_state("receiver", "refused")
        return match

    @api.model
    def _build_history(self, partners, today):
        Surplus = self.env["ecosymbio.surplus"].sudo().with_context(ecosymbio_no_auto_run=True)
        Need = self.env["ecosymbio.need"].sudo().with_context(ecosymbio_no_auto_run=True)
        month_start = today.replace(day=1)
        ctx = self.env["ecosymbio.match.run"].sudo()._build_context(
            self.env["ecosymbio.engine.config"].sudo()._get_active())
        for (key, sup, s_mat, rec, n_mat, kg, months, price), refused in (
                [(h, False) for h in HISTORY] + [(h, True) for h in REFUSALS]):
            for k in self._history_months(months, today):
                tag = "demo-h-%s-%02d" % (key, k)
                if Surplus.with_context(active_test=False).search_count([("note", "=", tag)]):
                    continue
                day = month_start - relativedelta(months=k) + timedelta(days=14)
                if k == 0:
                    day = today  # mois en cours : livraison du jour, jamais dans le futur
                window = dict(date_from=day - timedelta(days=10), date_to=day + timedelta(days=20), state="active",
                              note=tag)
                s = Surplus.create(dict(window, partner_id=partners[sup].id, material_id=self._ref("mat_" + s_mat).id,
                                        quantity=kg, unit_price=price))
                n = Need.create(dict(window, partner_id=partners[rec].id, material_id=self._ref("mat_" + n_mat).id,
                                     quantity=kg, max_distance_km=250))
                if refused:
                    self._refuse_now(s, n, ctx)
                    s.write({"state": "closed"})
                    n.write({"state": "closed"})
                    continue
                match = self._exchange_now(s, n, ctx)
                trx = match.transaction_ids[:1] if match else None
                if trx:
                    trx.action_done()
                    trx.write({"date_planned": day, "date_done": day})
                s.write({"state": "closed"})
                n.write({"state": "closed"})
        # le flux le plus regulier a une livraison du mois en cours, prevue et pas encore confirmee
        tag = "demo-h-pet-planned"
        if not Surplus.with_context(active_test=False).search_count([("note", "=", tag)]):
            window = dict(date_from=today - timedelta(days=20), date_to=today + timedelta(days=10), state="active",
                          note=tag)
            s = Surplus.create(dict(window, partner_id=partners["plastitun"].id,
                                    material_id=self._ref("mat_pet_flakes").id, quantity=1800, unit_price=0.25))
            n = Need.create(dict(window, partner_id=partners["emballsud"].id,
                                 material_id=self._ref("mat_pet_virgin").id, quantity=1800, max_distance_km=250))
            match = self._exchange_now(s, n)
            if match and match.transaction_ids:
                match.transaction_ids.write({"date_planned": today - timedelta(days=10)})
            s.write({"state": "matched"})
            n.write({"state": "matched"})

    @api.model
    def _age_demo_opportunities(self, surpluses, needs):
        """Recule de 3 semaines la creation des opportunites de reference encore ouvertes, pour illustrer la relance.

        Donnee de demonstration uniquement (dates techniques), signalee comme telle dans la documentation.
        """
        tags = {"demo-9", "demo-11"}
        matches = self.env["ecosymbio.match"].sudo().search([
            ("surplus_id", "in", surpluses.filtered(lambda r: r.note in tags).ids),
            ("state", "in", ("proposed", "interested"))])
        if matches:
            self.env.cr.execute("UPDATE ecosymbio_match SET create_date = create_date - interval '21 days' "
                                "WHERE id IN %s AND create_date > now() - interval '14 days'", (tuple(matches.ids),))
            matches.invalidate_recordset(["create_date"])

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

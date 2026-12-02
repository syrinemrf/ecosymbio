"""Donnees du tableau de bord de pilotage.

Principes :
- uniquement des agregats (jamais le nom d'une entreprise) : un decideur lit des tendances ;
- l'impact *realise* ne compte que les echanges termines ; les echanges prevus sont montres a part ;
- chaque chiffre de CO2 garde sa fourchette (bas / typique / haut) et la part de facteurs valides ;
- aucune valeur n'est inventee : sans donnee, le resultat est vide et l'interface le dit.
"""
import json
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from ..tools import resilience as res_tools

PERIODS = {"30": 30, "90": 90, "365": 365, "all": None}
ELIMINATION_LABELS = {
    "same_company": "Même entreprise des deux côtés",
    "material": "Matières incompatibles",
    "hazard": "Matière dangereuse non acceptée",
    "spec": "Qualité hors tolérance",
    "date": "Fenêtres de dates incompatibles",
    "distance": "Distance trop grande",
    "price": "Prix incompatible",
    "lot": "Lot minimum non atteint",
}


class Dashboard(models.AbstractModel):
    _name = "ecosymbio.dashboard"
    _description = "EcoSymbio steering dashboard data"

    @api.model
    def get_data(self, period="90"):
        if not self.env.user.has_group("ecosymbio_ai.group_ecosymbio_manager"):
            raise AccessError(_("Only EcoSymbio managers can open the steering dashboard."))
        period = period if period in PERIODS else "90"
        env = self.sudo().env
        today = fields.Date.context_today(self)
        days = PERIODS[period]
        start = today - timedelta(days=days) if days else None
        Trx = env["ecosymbio.transaction"]
        Match = env["ecosymbio.match"]

        done_domain = [("state", "=", "done")]
        if start:
            done_domain.append(("date_done", ">=", start))
        done = Trx.search(done_domain)
        planned = Trx.search([("state", "=", "planned")])
        computed = env["ecosymbio.resilience"]._compute()

        return {
            "period": period,
            "generated_on": str(today),
            "realised": self._totals(done),
            "planned": self._totals(planned),
            "network": self._network(env),
            "funnel": self._funnel(Match, start),
            "monthly": self._monthly(Trx, today),
            "by_material": self._by_material(done),
            "balance": self._balance(env),
            "flows": self._flows(done | planned),
            "territories": self._territories(done | planned),
            "map": self._map(env, done, planned),
            "engine": self._engine(env),
            "quality": self._quality(done),
            "pipeline": self._pipeline(Match),
            "resilience": env["ecosymbio.resilience"]._summary(computed=computed),
            "actions": self._actions(env, today, computed),
        }

    # ------------------------------------------------------------------ blocs

    @staticmethod
    def _totals(trx):
        n = len(trx)
        return {
            "count": n,
            "kg": sum(trx.mapped("quantity_kg")),
            "value": sum(trx.mapped("price_total")),
            "co2_low": sum(trx.mapped("co2_low")),
            "co2_typical": sum(trx.mapped("co2_typical")),
            "co2_high": sum(trx.mapped("co2_high")),
            "avg_distance_km": (sum(trx.mapped("distance_km")) / n) if n else None,
            # echanges dont l'impact n'a pas pu etre estime (pas de facteur d'emission) : jamais comptes comme zero
            "co2_missing": len(trx.filtered(lambda t: not t.co2_typical)),
        }

    @staticmethod
    def _network(env):
        members = env["res.partner"].search_count([("ecosymbio_member", "=", True)])
        active_s = env["ecosymbio.surplus"].search([("state", "=", "active")])
        active_n = env["ecosymbio.need"].search([("state", "=", "active")])
        by_sector = {}
        for partner in env["res.partner"].search([("ecosymbio_member", "=", True)]):
            key = partner.ecosymbio_sector or "other"
            by_sector[key] = by_sector.get(key, 0) + 1
        sector_names = dict(env["res.partner"]._fields["ecosymbio_sector"].selection)
        return {
            "members": members,
            "active_surplus": len(active_s), "active_need": len(active_n),
            "surplus_kg": sum(active_s.mapped("quantity_kg")), "need_kg": sum(active_n.mapped("quantity_kg")),
            "sectors": sorted(
                ({"key": k, "label": sector_names.get(k, k), "count": v} for k, v in by_sector.items()),
                key=lambda r: -r["count"]),
        }

    @staticmethod
    def _funnel(Match, start):
        domain = [("create_date", ">=", start)] if start else []
        counts = {r["state"]: r["state_count"] for r in Match.read_group(domain, ["state"], ["state"])}
        agreed = counts.get("agreed", 0)
        refused = counts.get("refused", 0)
        decided = agreed + refused
        scores = Match.search(domain + [("state", "=", "agreed")]).mapped("final_score")
        return {
            "proposed": counts.get("proposed", 0), "interested": counts.get("interested", 0),
            "agreed": agreed, "refused": refused, "expired": counts.get("expired", 0),
            "agreement_rate": (agreed / decided) if decided else None,
            "decided": decided,
            "avg_score_agreed": (sum(scores) / len(scores)) if scores else None,
        }

    @staticmethod
    def _monthly(Trx, today):
        first = (today - relativedelta(months=11)).replace(day=1)  # toujours 12 mois : une tendance
        rows = Trx.search([("state", "=", "done"), ("date_done", ">=", first)])
        buckets = {}
        cursor = first
        while cursor <= today:
            buckets[cursor.strftime("%Y-%m")] = {"kg": 0.0, "low": 0.0, "typical": 0.0, "high": 0.0, "count": 0}
            cursor += relativedelta(months=1)
        for rec in rows:
            b = buckets.get(rec.date_done.strftime("%Y-%m"))
            if b is not None:
                b["kg"] += rec.quantity_kg
                b["low"] += rec.co2_low
                b["typical"] += rec.co2_typical
                b["high"] += rec.co2_high
                b["count"] += 1
        return [dict(month=m, **v) for m, v in buckets.items()]

    @staticmethod
    def _by_material(done):
        agg = {}
        for rec in done:
            name = rec.material_id.name
            row = agg.setdefault(name, {"label": name, "kg": 0.0, "co2": 0.0})
            row["kg"] += rec.quantity_kg
            row["co2"] += rec.co2_typical
        return sorted(agg.values(), key=lambda r: -r["kg"])[:8]

    @staticmethod
    def _balance(env):
        """Offre et demande publiees, par categorie : montre ou il manque des preneurs ou des fournisseurs."""
        supply = {r["category_id"][0]: (r["category_id"][1], r["quantity_kg"]) for r in env[
            "ecosymbio.surplus"].read_group([("state", "=", "active")], ["quantity_kg:sum"], ["category_id"])
            if r["category_id"]}
        demand = {r["category_id"][0]: (r["category_id"][1], r["quantity_kg"]) for r in env[
            "ecosymbio.need"].read_group([("state", "=", "active")], ["quantity_kg:sum"], ["category_id"])
            if r["category_id"]}
        rows = []
        for cid in set(supply) | set(demand):
            label = (supply.get(cid) or demand.get(cid))[0]
            s = supply.get(cid, (label, 0.0))[1]
            n = demand.get(cid, (label, 0.0))[1]
            rows.append({"label": label.split("/")[-1].strip(), "supply_kg": s, "need_kg": n, "gap_kg": s - n})
        rows.sort(key=lambda r: -(r["supply_kg"] + r["need_kg"]))
        return rows[:8]

    @staticmethod
    def _flows(trx):
        sector_names = dict(trx.env["res.partner"]._fields["ecosymbio_sector"].selection)
        agg = {}
        for rec in trx:
            a = rec.supplier_id.ecosymbio_sector or "other"
            b = rec.receiver_id.ecosymbio_sector or "other"
            row = agg.setdefault((a, b), {"from": sector_names.get(a, a), "to": sector_names.get(b, b),
                                          "kg": 0.0, "co2": 0.0, "count": 0})
            row["kg"] += rec.quantity_kg
            row["co2"] += rec.co2_typical
            row["count"] += 1
        return sorted(agg.values(), key=lambda r: -r["kg"])[:6]

    @staticmethod
    def _territories(trx):
        agg = {}
        for rec in trx:
            gov = rec.supplier_id.ecosymbio_governorate or "Non renseigné"
            row = agg.setdefault(gov, {"label": gov, "kg": 0.0, "count": 0})
            row["kg"] += rec.quantity_kg
            row["count"] += 1
        return sorted(agg.values(), key=lambda r: -r["kg"])[:6]

    @staticmethod
    def _map(env, done, planned):
        """Sites des membres et flux entre eux. Aucun nom : un secteur et un gouvernorat par site."""
        sector_names = dict(env["res.partner"]._fields["ecosymbio_sector"].selection)
        sites = []
        for p in env["res.partner"].search([("ecosymbio_member", "=", True)]):
            if p.ecosymbio_latitude or p.ecosymbio_longitude:
                domain = [("partner_id", "=", p.id), ("state", "=", "active")]
                n_listings = env["ecosymbio.surplus"].search_count(domain) + env["ecosymbio.need"].search_count(domain)
                sites.append({"id": p.id, "lat": p.ecosymbio_latitude, "lon": p.ecosymbio_longitude,
                              "sector": sector_names.get(p.ecosymbio_sector, "Autre"),
                              "governorate": p.ecosymbio_governorate or "", "listings": n_listings})
        flows = {}
        for status, records in (("realised", done), ("planned", planned)):
            for rec in records:
                key = (rec.supplier_id.id, rec.receiver_id.id, status)
                row = flows.setdefault(key, {"from": rec.supplier_id.id, "to": rec.receiver_id.id,
                                             "status": status, "kg": 0.0})
                row["kg"] += rec.quantity_kg
        return {"sites": sites, "flows": list(flows.values())}

    @staticmethod
    def _engine(env):
        run = env["ecosymbio.match.run"].search([("n_pairs", ">", 0)], order="id desc", limit=1)
        if not run:
            return None
        try:
            detail = json.loads(run.elimination_detail or "{}")
        except ValueError:
            detail = {}
        live = env["ecosymbio.match"].search([("state", "in", ("proposed", "interested", "agreed"))])
        robust = live.mapped("robustness_share")
        return {
            "avg_robustness": (sum(robust) / len(robust)) if robust else None,
            "date": fields.Datetime.to_string(run.create_date),
            "pairs": run.n_pairs, "eliminated": run.n_eliminated, "below_threshold": run.n_below_threshold,
            "created": run.n_created,
            "reasons": sorted(({"label": ELIMINATION_LABELS.get(k, k), "count": v} for k, v in detail.items()),
                              key=lambda r: -r["count"]),
        }

    @staticmethod
    def _quality(done):
        co2 = sum(done.mapped("co2_typical"))
        validated = sum(done.filtered("co2_validated").mapped("co2_typical"))
        return {"validated_share": (validated / co2) if co2 else None}

    @staticmethod
    def _pipeline(Match):
        """Ce qui est en jeu si les entreprises repondent : opportunites ouvertes, pas encore acceptees."""
        live = Match.search([("state", "in", ("proposed", "interested"))])
        return {"count": len(live), "kg": sum(live.mapped("quantity_kg")),
                "co2_typical": sum(live.mapped("co2_typical")),
                "interested": len(live.filtered(lambda m: m.state == "interested"))}

    # ------------------------------------------------------------------ aide a la decision

    @api.model
    def _actions(self, env, today, computed):
        """Actions recommandees au facilitateur, chacune motivee par des chiffres et reliee aux fiches concernees.

        Regles explicites (pas d'apprentissage) ; priorite haute quand un impact estime ou un risque de rupture
        est en jeu. Chaque action ouvre la liste exacte des enregistrements qui la justifient.
        """
        _links, _b_in, _b_out, res = computed
        Match, Trx = env["ecosymbio.match"], env["ecosymbio.transaction"]
        Surplus, Need = env["ecosymbio.surplus"], env["ecosymbio.need"]
        actions = []

        def add(level, title, detail, model, ids, kg=0.0, co2=0.0, button="Voir"):
            if ids:
                actions.append({"level": level, "title": title, "detail": detail, "model": model,
                                "domain": [["id", "in", list(ids)]], "count": len(ids), "kg": kg, "co2": co2,
                                "button": button})

        stale = Match.search([("state", "in", ("proposed", "interested")),
                              ("create_date", "<", fields.Datetime.to_string(today - timedelta(days=14)))])
        add("high" if sum(stale.mapped("co2_typical")) > 0 else "medium",
            "Relancer %d opportunité(s) sans réponse depuis plus de 14 jours" % len(stale),
            "Sans réponse, elles expireront au prochain calcul du moteur. Une relance personnalisée (téléphone, "
            "visite) est le levier le plus efficace du facilitateur.",
            "ecosymbio.match", stale.ids, sum(stale.mapped("quantity_kg")), sum(stale.mapped("co2_typical")),
            "Voir les opportunités")

        overdue = Trx.search([("state", "=", "planned"), ("date_planned", "<", today - timedelta(days=7))])
        add("medium", "Faire confirmer %d échange(s) prévu(s) dont la date est passée" % len(overdue),
            "Tant qu'un échange n'est pas confirmé par les deux parties, son impact n'est pas compté comme réalisé.",
            "ecosymbio.transaction", overdue.ids, sum(overdue.mapped("quantity_kg")),
            sum(overdue.mapped("co2_typical")), "Voir les échanges")

        fragile = [r for r in res["in"]["streams"] if r["status"] == res_tools.FRAGILE]
        if fragile:
            receivers = {r["company"] for r in fragile}
            add("high", "Sécuriser %d flux d'approvisionnement qui dépendent d'un seul fournisseur, sans secours"
                % len(fragile),
                "Si ce fournisseur s'arrête, le preneur n'a aucune alternative publiée (Xu et al., 2026 : diversité "
                "des fournisseurs et accès à des secours renforcent la résilience). Recruter un second fournisseur "
                "de ces matières : " + ", ".join(sorted({env["ecosymbio.material"].browse(r["material"]).name
                                                          for r in fragile})) + ".",
                "res.partner", receivers, sum(r["kg"] for r in fragile), sum(r["co2"] for r in fragile),
                "Voir les entreprises dépendantes")

        single = {(r["company"], r["material"]): set(r["partners"]) for r in res["in"]["streams"]
                  if r["n_current"] == 1}
        diversify = Match.search([("state", "in", ("proposed", "interested"))]).filtered(
            lambda m: (m.receiver_id.id, m.need_material_id.id) in single
            and m.supplier_id.id not in single[(m.receiver_id.id, m.need_material_id.id)])
        add("medium", "Encourager %d opportunité(s) qui donneraient un second fournisseur à un flux mono-source"
            % len(diversify),
            "Ces opportunités ne sont pas seulement un gain d'impact : elles réduisent la dépendance d'un preneur "
            "à un fournisseur unique.",
            "ecosymbio.match", diversify.ids, sum(diversify.mapped("quantity_kg")),
            sum(diversify.mapped("co2_typical")), "Voir les opportunités")

        live = ("proposed", "interested", "agreed")
        expiring = Surplus.search([("state", "=", "active"), ("date_to", ">=", today),
                                   ("date_to", "<=", today + timedelta(days=30))]).filtered(
            lambda s: not s.match_ids.filtered(lambda m: m.state in live))
        add("medium", "Trouver un preneur pour %d surplus qui expirent dans les 30 jours" % len(expiring),
            "Aucune opportunité n'est ouverte : sans action, ces matières risquent d'aller en décharge. Pistes : "
            "élargir la distance acceptée, réduire le lot minimum, solliciter un recycleur.",
            "ecosymbio.surplus", expiring.ids, sum(expiring.mapped("quantity_kg")), 0.0, "Voir les surplus")

        orphan = Need.search([("state", "=", "active")]).filtered(
            lambda n: not n.match_ids.filtered(lambda m: m.state in live))
        add("info", "Recruter des fournisseurs pour %d besoin(s) sans aucune offre compatible" % len(orphan),
            "Ces besoins signalent une demande non satisfaite dans le territoire : ce sont des cibles de prospection.",
            "ecosymbio.need", orphan.ids, sum(orphan.mapped("quantity_kg")), 0.0, "Voir les besoins")

        start = today - timedelta(days=365)
        negative = Trx.search([("state", "in", ("planned", "done")), ("co2_typical", "<", 0),
                               "|", ("date_done", "=", False), ("date_done", ">=", start)])
        add("medium", "Réexaminer %d échange(s) dont le bilan CO₂e estimé est négatif" % len(negative),
            "Le transport émet plus que ce que la matière évite (matière vierge peu émissive, longue distance). "
            "L'échange peut rester utile (déchet évité, coût), mais il ne doit pas être présenté comme un gain "
            "climatique : rapprocher les partenaires ou mutualiser les transports.",
            "ecosymbio.transaction", negative.ids, sum(negative.mapped("quantity_kg")),
            sum(negative.mapped("co2_typical")), "Voir les échanges")

        shown, covered = 0, set()
        for crit in res["critical"]:
            # un meme lien bilateral rend critiques ses deux membres : une seule action par lien
            if shown >= 2 or set(crit["pairs"]) <= covered:
                continue
            covered |= set(crit["pairs"])
            shown += 1
            partner = env["res.partner"].browse(crit["partner"])
            add("high" if crit["kg"] >= 1000 else "medium",
                "Point de défaillance unique : %s" % env["ecosymbio.resilience"]._label(partner),
                "Cette entreprise est %s, sans secours publié, pour %d flux (%.1f t sur 12 mois). Préparer une "
                "solution de continuité : un second partenaire, ou un stock tampon chez le preneur (Mollica et al., "
                "2026)." % (" et ".join({"supplier": "le seul fournisseur", "receiver": "le seul preneur"}[r]
                                        for r in crit["roles"]), crit["streams"], crit["kg"] / 1000.0),
                "res.partner", [partner.id], crit["kg"], crit["co2"], "Ouvrir la fiche")

        order = {"high": 0, "medium": 1, "info": 2}
        actions.sort(key=lambda a: (order[a["level"]], -a["co2"], -a["kg"]))
        return actions

    # ------------------------------------------------------------------ vue d'une entreprise (portail, API)

    MIN_PEERS = 5  # en dessous, aucune comparaison : un agregat sur trop peu d'entreprises les rendrait reconnaissables

    @api.model
    def _company_summary(self, company):
        """Aide a la decision pour UNE entreprise. N'expose que ses propres donnees et des agregats anonymes.

        Methode privee (non appelable a distance) : l'appelant fournit l'entreprise deduite de l'utilisateur.
        """
        env = self.sudo().env
        company = company.commercial_partner_id
        today = fields.Date.context_today(self)
        Trx = env["ecosymbio.transaction"]
        mine = Trx.search([("state", "=", "done"), "|", ("supplier_id", "=", company.id),
                           ("receiver_id", "=", company.id)])
        first = (today - relativedelta(months=5)).replace(day=1)
        months, cursor = [], first
        while cursor <= today:
            key = cursor.strftime("%Y-%m")
            rows = mine.filtered(lambda t, k=key: t.date_done and t.date_done.strftime("%Y-%m") == k)
            months.append({"month": key, "label": cursor.strftime("%m/%y"), "kg": sum(rows.mapped("quantity_kg")),
                           "co2": sum(rows.mapped("co2_typical"))})
            cursor += relativedelta(months=1)
        peak = max([m["kg"] for m in months] + [0])
        for m in months:
            m["width"] = int(round(100 * m["kg"] / peak)) if peak else 0

        start = today - timedelta(days=365)
        per = {}
        for t in Trx.search([("state", "=", "done"), ("date_done", ">=", start)]):
            for p in (t.supplier_id.id, t.receiver_id.id):
                per[p] = per.get(p, 0.0) + t.co2_typical
        benchmark = None
        if len(per) >= self.MIN_PEERS:
            values = sorted(per.values())
            own = per.get(company.id, 0.0)
            rank = sum(1 for v in values if v <= own) / len(values)
            half = len(values) // 2
            median = values[half] if len(values) % 2 else (values[half - 1] + values[half]) / 2
            benchmark = {"mine": own, "median": median, "peers": len(values),
                         "tier": "tiers le plus actif" if rank > 2 / 3 else (
                             "tiers intermédiaire" if rank > 1 / 3 else "tiers le moins actif")}

        live = ("proposed", "interested", "agreed")
        expiring = env["ecosymbio.surplus"].search([
            ("partner_id", "child_of", company.id), ("state", "=", "active"),
            ("date_to", ">=", today), ("date_to", "<=", today + timedelta(days=30))]).filtered(
            lambda s: not s.match_ids.filtered(lambda m: m.state in live))
        orphan = env["ecosymbio.need"].search([
            ("partner_id", "child_of", company.id), ("state", "=", "active")]).filtered(
            lambda n: not n.match_ids.filtered(lambda m: m.state in live))
        own_res = env["ecosymbio.resilience"]._for_company(company)
        return {
            "orphan_needs": [{"id": n.id, "reference": n.reference, "material": n.material_id.name,
                              "kg": n.quantity_kg} for n in orphan],
            "months": months, "benchmark": benchmark,
            "supply": own_res["supply"], "outlets": own_res["outlets"],
            "expiring": [{"id": s.id, "reference": s.reference, "material": s.material_id.name,
                          "kg": s.quantity_kg, "date_to": s.date_to} for s in expiring],
            "realised_12m": {"kg": sum(mine.filtered(lambda t: t.date_done >= start).mapped("quantity_kg")),
                             "co2_typical": per.get(company.id, 0.0)},
        }

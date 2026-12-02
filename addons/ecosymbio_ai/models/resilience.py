"""Resilience du reseau : relie les donnees de la plateforme aux calculs purs de tools/resilience.py.

Les liens sont les echanges realises sur les 12 derniers mois et les echanges prevus (acceptes par les deux
parties). Un secours est une annonce ACTIVE d'un autre membre, compatible au sens du moteur (meme regle de
compatibilite des matieres, meme distance maximale) : on n'invente aucun partenaire.
Les sorties ne contiennent que des identifiants et des libelles anonymes (secteur, gouvernorat).
"""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from ..tools import resilience, scoring

WINDOW_DAYS = 365
STATUS_LABELS = {
    resilience.SECURE: "Diversifié",
    resilience.BACKED: "Un seul partenaire, secours disponible",
    resilience.FRAGILE: "Un seul partenaire, sans secours",
}


class Resilience(models.AbstractModel):
    _name = "ecosymbio.resilience"
    _description = "EcoSymbio network resilience analysis"

    # ------------------------------------------------------------------ donnees

    @api.model
    def _links(self):
        env = self.sudo().env
        start = fields.Date.context_today(self) - timedelta(days=WINDOW_DAYS)
        trx = env["ecosymbio.transaction"].search([
            "|", ("state", "=", "planned"), "&", ("state", "=", "done"), ("date_done", ">=", start)])
        agg = {}
        for t in trx:
            match = t.match_id
            key = (t.supplier_id.id, t.receiver_id.id, match.material_id.id, match.need_material_id.id)
            row = agg.setdefault(key, {"supplier": key[0], "receiver": key[1], "s_mat": key[2], "n_mat": key[3],
                                       "kg": 0.0, "co2": 0.0})
            row["kg"] += t.quantity_kg
            row["co2"] += t.co2_typical
        return list(agg.values())

    @api.model
    def _compatible(self, ctx, m_from, m_to):
        sim, _source = self.env["ecosymbio.match.run"]._material_similarity(m_from, m_to, ctx["compat"])
        return sim >= ctx["config"].min_material

    @api.model
    def _distance_ok(self, ctx, a, b, max_km=None):
        Run = self.env["ecosymbio.match.run"]
        ca, cb = Run._coords(a), Run._coords(b)
        if not (ca and cb):
            return True  # meme convention que le moteur : distance inconnue n'elimine pas
        limit = max_km or ctx["config"].default_max_distance_km
        return scoring.haversine_km(ca[0], ca[1], cb[0], cb[1]) <= limit

    @api.model
    def _backups(self, links):
        env = self.sudo().env
        Run = env["ecosymbio.match.run"]
        ctx = Run._build_context(env["ecosymbio.engine.config"]._get_active())
        Partner, Material = env["res.partner"], env["ecosymbio.material"]
        surpluses = env["ecosymbio.surplus"].search([("state", "=", "active")])
        needs = env["ecosymbio.need"].search([("state", "=", "active")])
        b_in, b_out = {}, {}
        for link in links:
            key_in = (link["receiver"], link["n_mat"])
            if key_in not in b_in:
                receiver, n_mat = Partner.browse(link["receiver"]), Material.browse(link["n_mat"])
                pool = {}
                for s in surpluses:
                    p = s.partner_id.commercial_partner_id
                    if p == receiver or s.material_id.hazardous:
                        continue
                    if self._compatible(ctx, s.material_id, n_mat) and self._distance_ok(ctx, p, receiver):
                        # une quantite deja reservee (interet) pour CE preneur reste un secours pour lui
                        reserved = sum(m.quantity_kg for m in s.match_ids
                                       if m.state == "interested" and m.receiver_id == receiver)
                        pool[p.id] = pool.get(p.id, 0.0) + s.available_kg + reserved
                b_in[key_in] = pool
            key_out = (link["supplier"], link["s_mat"])
            if key_out not in b_out:
                supplier, s_mat = Partner.browse(link["supplier"]), Material.browse(link["s_mat"])
                pool = {}
                for n in needs:
                    p = n.partner_id.commercial_partner_id
                    if p == supplier or (s_mat.hazardous and not n.accept_hazardous):
                        continue
                    if self._compatible(ctx, s_mat, n.material_id) and self._distance_ok(
                            ctx, supplier, p, n.max_distance_km):
                        pool[p.id] = pool.get(p.id, 0.0) + n.quantity_kg
                b_out[key_out] = pool
        return b_in, b_out

    @api.model
    def _label(self, partner):
        sectors = dict(partner._fields["ecosymbio_sector"].selection)
        # le numero de site distingue deux membres de meme secteur et gouvernorat, sans reveler leur nom
        return "%s · %s (site %d)" % (sectors.get(partner.ecosymbio_sector, "Autre"),
                                      partner.ecosymbio_governorate or "gouvernorat non renseigné", partner.id)

    # ------------------------------------------------------------------ API du module

    @api.model
    def _compute(self):
        links = self._links()
        b_in, b_out = self._backups(links)
        return links, b_in, b_out, resilience.analyse(links, b_in, b_out)

    @api.model
    def _decorate(self, rows):
        env = self.sudo().env
        Partner, Material = env["res.partner"], env["ecosymbio.material"]
        out = []
        for r in rows:
            out.append(dict(
                {k: v for k, v in r.items() if k != "partners"},
                company_label=self._label(Partner.browse(r["company"])),
                material_label=Material.browse(r["material"]).name,
                status_label=STATUS_LABELS.get(r.get("status"), ""),
            ))
        return out

    @api.model
    def _summary(self, limit=8, computed=None):
        """Bloc du tableau de bord de pilotage (gestionnaires). `computed` evite de recalculer l'analyse."""
        _links, _b_in, _b_out, res = computed or self._compute()
        Partner = self.sudo().env["res.partner"]
        return {
            "window_days": WINDOW_DAYS,
            "supply": dict({k: v for k, v in res["in"].items() if k != "streams"},
                           by_status={st: sum(r["kg"] for r in res["in"]["streams"] if r["status"] == st)
                                      for st in (resilience.SECURE, resilience.BACKED, resilience.FRAGILE)}),
            "outlet": {k: v for k, v in res["out"].items() if k != "streams"},
            "at_risk": self._decorate([r for r in res["in"]["streams"] if r["status"] != resilience.SECURE][:limit]),
            "outlets_at_risk": self._decorate(
                [r for r in res["out"]["streams"] if r["status"] != resilience.SECURE][:limit]),
            "critical": [dict(c, label=self._label(Partner.browse(c["partner"])),
                              role_label=" et ".join({"supplier": "seul fournisseur", "receiver": "seul preneur"}[r]
                                                     for r in c["roles"]))
                         for c in res["critical"][:5]],
            "sites": [{"id": p.id, "label": self._label(p)} for p in Partner.search(
                [("ecosymbio_member", "=", True)], order="ecosymbio_sector, ecosymbio_governorate, id")],
        }

    @api.model
    def simulate_failure(self, partner_id):
        """Que se passe-t-il si cette entreprise quitte le reseau ? (gestionnaires uniquement)"""
        if not self.env.user.has_group("ecosymbio_ai.group_ecosymbio_manager"):
            raise AccessError(_("Only EcoSymbio managers can run a failure simulation."))
        links, b_in, b_out, _res = self._compute()
        sim = resilience.simulate(links, b_in, b_out, int(partner_id))
        Partner = self.sudo().env["res.partner"]
        sim["label"] = self._label(Partner.browse(int(partner_id)))
        sim["rows"] = self._decorate(sim["rows"])
        return sim

    @api.model
    def _for_company(self, partner):
        """Vue d'UNE entreprise sur ses propres flux : comptes seulement, jamais l'identite des autres."""
        _links, _b_in, _b_out, res = self._compute()
        pid = partner.commercial_partner_id.id
        Material = self.sudo().env["ecosymbio.material"]

        def mine(rows):
            return [{
                "material": Material.browse(r["material"]).name, "kg": r["kg"], "co2": r["co2"],
                "n_current": r["n_current"], "n_backup": r["n_backup"], "status": r["status"],
                "status_label": STATUS_LABELS[r["status"]],
            } for r in rows if r["company"] == pid]

        return {"supply": mine(res["in"]["streams"]), "outlets": mine(res["out"]["streams"]),
                "network_coverage": res["in"]["coverage"]}

    @api.model
    def _diversification(self, match):
        """Pour le PRENEUR d'une opportunite : ajouterait-elle un second fournisseur a un flux aujourd'hui mono-source ?

        Renvoie un dict (matiere, masse du flux sur 12 mois) ou None. N'indique jamais qui est le fournisseur actuel.
        """
        match = match.sudo()
        key = (match.receiver_id.id, match.need_material_id.id)
        suppliers = {}
        for link in self._links():
            if (link["receiver"], link["n_mat"]) == key:
                suppliers[link["supplier"]] = suppliers.get(link["supplier"], 0.0) + link["kg"]
        if len(suppliers) != 1 or match.supplier_id.id in suppliers:
            return None
        return {"material": match.need_material_id.name, "kg": sum(suppliers.values())}

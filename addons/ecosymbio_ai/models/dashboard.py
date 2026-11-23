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

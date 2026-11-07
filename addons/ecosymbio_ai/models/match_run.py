import json
import time

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from ..tools import precedent, scoring

SECTOR_LABEL_FALLBACK = "secteur non precise"
PRECEDENT_CONFIG = precedent.Config(mode="kernel")   # lambda = 0.5, alpha = 1 : fixes a priori, voir l'evaluation


class MatchRun(models.Model):
    _name = "ecosymbio.match.run"
    _description = "Matching engine execution"
    _order = "create_date desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    trigger = fields.Selection(
        [("manual", "Manual"), ("cron", "Scheduled"), ("publication", "Publication"), ("test", "Test")],
        default="manual",
    )
    user_id = fields.Many2one("res.users", default=lambda self: self.env.user, readonly=True)
    config_snapshot = fields.Text(readonly=True, help="Frozen parameters: the run can be replayed.")
    n_surplus = fields.Integer(readonly=True)
    n_need = fields.Integer(readonly=True)
    n_pairs = fields.Integer(string="Pairs evaluated", readonly=True)
    n_eliminated = fields.Integer(string="Eliminated (stage 1)", readonly=True)
    n_below_threshold = fields.Integer(readonly=True)
    n_created = fields.Integer(readonly=True)
    n_updated = fields.Integer(readonly=True)
    n_expired = fields.Integer(readonly=True)
    elimination_detail = fields.Text(readonly=True)
    duration_ms = fields.Integer(readonly=True)
    match_ids = fields.One2many("ecosymbio.match", "run_id")

    @api.depends("create_date", "trigger")
    def _compute_name(self):
        for rec in self:
            rec.name = "RUN/%s/%s" % (rec.id or 0, rec.trigger or "")

    # ------------------------------------------------------------------ public

    def action_run_engine(self):
        """Bouton du gestionnaire : relance le moteur sur l'ensemble des annonces."""
        if not self.env.user.has_group("ecosymbio_ai.group_ecosymbio_manager"):
            raise AccessError(_("Only EcoSymbio managers can run the engine."))
        run = self.sudo()._run_engine(trigger="manual")
        return {
            "type": "ir.actions.act_window", "res_model": "ecosymbio.match.run", "res_id": run.id,
            "view_mode": "form", "target": "current",
        }

    # ----------------------------------------------------------------- private

    @api.model
    def _cron_run_engine(self):
        self._run_engine(trigger="cron")

    @api.model
    def _run_engine(self, trigger="manual"):
        started = time.monotonic()
        env = self.env
        config = env["ecosymbio.engine.config"].sudo()._get_active()
        weights = config._weights()
        surpluses = env["ecosymbio.surplus"].sudo().search([("state", "=", "active")])
        needs = env["ecosymbio.need"].sudo().search([("state", "=", "active")])
        ctx = self._build_context(config)

        existing = {
            (m.surplus_id.id, m.need_id.id): m
            for m in env["ecosymbio.match"].sudo().with_context(active_test=False).search([])
        }
        committed_pairs = {k for k, m in existing.items() if m.state in ("interested", "agreed")}
        rem_s = {s.id: s.quantity_kg for s in surpluses}
        rem_n = {n.id: n.quantity_kg for n in needs}
        for (sid, nid), m in existing.items():
            if (sid, nid) in committed_pairs:
                if sid in rem_s:
                    rem_s[sid] = max(0.0, rem_s[sid] - m.quantity_kg)
                if nid in rem_n:
                    rem_n[nid] = max(0.0, rem_n[nid] - m.quantity_kg)

        eliminated = {}
        candidates = []
        n_pairs = n_below = 0
        for s in surpluses:
            for n in needs:
                if (s.id, n.id) in committed_pairs:
                    continue
                n_pairs += 1
                result = self._evaluate_pair(s, n, ctx)
                if result.get("reason"):
                    eliminated[result["reason"]] = eliminated.get(result["reason"], 0) + 1
                    continue
                final, used = scoring.combine(result["scores"], weights)
                if final < config.min_score:
                    n_below += 1
                    continue
                result.update(final=final, used=used)
                candidates.append((s, n, result))

        candidates.sort(key=lambda c: (-c[2]["final"], c[0].id, c[1].id))
        allocated = {}
        for s, n, result in candidates:
            qty = min(rem_s[s.id], rem_n[n.id])
            if qty <= 0 or qty < s.min_lot_kg:
                eliminated["lot"] = eliminated.get("lot", 0) + 1
                continue
            rem_s[s.id] -= qty
            rem_n[n.id] -= qty
            allocated[(s.id, n.id)] = (s, n, result, qty)

        run = self.sudo().create({
            "trigger": trigger, "user_id": env.user.id,
            "config_snapshot": json.dumps(config._snapshot(), sort_keys=True),
            "n_surplus": len(surpluses), "n_need": len(needs),
        })
        n_created = n_updated = n_expired = 0
        Match = env["ecosymbio.match"].sudo()
        for key, (s, n, result, qty) in allocated.items():
            vals = self._match_values(s, n, result, qty, run, weights)
            match = existing.get(key)
            if match is None:
                match = Match.create(vals)
                n_created += 1
                match._notify_created()
            elif match.state in ("proposed", "expired"):
                changed = any(
                    (match[k] != v if not isinstance(v, float) else abs(match[k] - v) > 1e-6)
                    for k, v in vals.items() if k not in ("run_id", "surplus_id", "need_id")
                )
                if changed or match.state == "expired":
                    match.write(dict(vals, state="proposed"))
                    n_updated += 1
        for key, match in existing.items():
            if key not in allocated and key not in committed_pairs and match.state == "proposed":
                match.write({"state": "expired"})
                n_expired += 1

        run.write({
            "n_pairs": n_pairs, "n_eliminated": sum(eliminated.values()), "n_below_threshold": n_below,
            "n_created": n_created, "n_updated": n_updated, "n_expired": n_expired,
            "elimination_detail": json.dumps(eliminated, sort_keys=True),
            "duration_ms": int((time.monotonic() - started) * 1000),
        })
        return run

    # ------------------------------------------------------------ engine core

    def _build_context(self, config):
        env = self.env
        compat = {
            (c.material_from_id.id, c.material_to_id.id): c.score
            for c in env["ecosymbio.material.compatibility"].sudo().search([])
        }
        return {"config": config, "compat": compat, "precedents": env["ecosymbio.precedent"].sudo()._corpus(),
                "prec_cache": {}}

    @staticmethod
    def _coords(partner):
        lat, lon = partner.ecosymbio_latitude, partner.ecosymbio_longitude
        if not lat and not lon:
            return None
        return lat, lon

    def _material_similarity(self, m_from, m_to, compat):
        if m_from.id == m_to.id:
            return 1.0, "meme matiere"
        explicit = compat.get((m_from.id, m_to.id))
        if explicit is not None:
            return explicit, "compatibilite explicite"
        sim = scoring.wu_palmer(m_from.category_id.parent_path, m_to.category_id.parent_path)
        return sim, "taxonomie (Wu-Palmer)"

    def _evaluate_pair(self, s, n, ctx):
        """Etage 1 (elimination) puis calcul des cinq scores. Sans effet de bord."""
        config = ctx["config"]
        sp, np_ = s.partner_id.commercial_partner_id, n.partner_id.commercial_partner_id
        if sp == np_:
            return {"reason": "same_company"}
        s_mat, mat_source = self._material_similarity(s.material_id, n.material_id, ctx["compat"])
        if s_mat < config.min_material:
            return {"reason": "material"}
        if s.material_id.hazardous and not n.accept_hazardous:
            return {"reason": "hazard"}

        notes = []
        for line in n.spec_line_ids:
            sline = s.spec_line_ids.filtered(lambda sl, p=line.parameter_id: sl.parameter_id == p)[:1]
            if not sline:
                notes.append("%s non renseigne par l'offreur" % line.parameter_id.name)
                continue
            if (line.has_min and sline.value < line.min_value) or (line.has_max and sline.value > line.max_value):
                return {"reason": "spec"}

        s_date = scoring.date_score(s.date_from, s.date_to, n.date_from, n.date_to)
        if s_date is not None and s_date <= 0.0:
            return {"reason": "date"}

        max_km = n.max_distance_km or config.default_max_distance_km
        distance = None
        s_dist = None
        cs, cn = self._coords(sp), self._coords(np_)
        if cs and cn:
            distance = scoring.haversine_km(cs[0], cs[1], cn[0], cn[1])
            if distance > max_km:
                return {"reason": "distance"}
            s_dist = scoring.distance_score(distance, max_km)
        else:
            notes.append("distance inconnue (coordonnees absentes)")

        if n.max_price_per_kg and s.unit_price > n.max_price_per_kg:
            return {"reason": "price"}

        qty = min(s.quantity_kg, n.quantity_kg)
        if qty < s.min_lot_kg:
            return {"reason": "lot"}

        s_prec, prec_evidence = self._precedent_score(s, n, ctx)

        impact = self.env["ecosymbio.impact"]._estimate(s.material_id, n.material_id, qty, distance)
        s_eco = None
        if impact and impact["virgin_typical"] > 0:
            s_eco = scoring.clamp(impact["per_kg_typical"] / impact["virgin_typical"])
            notes.extend(impact["notes"])
        else:
            notes.append("impact non estimable (facteurs absents)")

        return {
            "scores": {
                "material": s_mat, "quantity": scoring.quantity_score(s.quantity_kg, n.quantity_kg),
                "distance": s_dist, "date": s_date, "eco": s_eco, "precedent": s_prec,
            },
            "prec_evidence": prec_evidence,
            "mat_source": mat_source, "distance": distance, "impact": impact, "notes": notes,
        }

    def _precedent_score(self, s, n, ctx):
        """S_p : plausibilite de la filiere d'apres des echanges reels documentes (voir tools/precedent.py).

        None (critere ignore, poids renormalises) si un code manque ou si aucun cas documente n'est assez proche :
        l'absence de precedent n'est pas une preuve d'incompatibilite, la bibliotheque etant petite et europeenne.
        """
        ewc = s.material_id.ewc_code
        donor = precedent.normalise_nace(s.partner_id.commercial_partner_id.ecosymbio_nace_code)
        receiver = precedent.normalise_nace(n.partner_id.commercial_partner_id.ecosymbio_nace_code)
        if not (ewc and donor and receiver and ctx["precedents"]):
            return None, []
        key = (ewc, donor, receiver)
        if key not in ctx["prec_cache"]:
            value, evidence = precedent.score(ctx["precedents"], ewc, donor, receiver, PRECEDENT_CONFIG)
            ctx["prec_cache"][key] = (value, evidence) if evidence else (None, [])
        return ctx["prec_cache"][key]

    def _match_values(self, s, n, result, qty, run, weights):
        sc = result["scores"]
        impact = result["impact"]
        co2 = {"co2_low": 0.0, "co2_typical": 0.0, "co2_high": 0.0, "co2_validated": False}
        if impact:
            per_kg = {k: impact[k] / (min(s.quantity_kg, n.quantity_kg) or 1.0) for k in ("low", "typical", "high")}
            co2 = {
                "co2_low": per_kg["low"] * qty, "co2_typical": per_kg["typical"] * qty,
                "co2_high": per_kg["high"] * qty, "co2_validated": impact["validated"],
            }
        return {
            "surplus_id": s.id, "need_id": n.id, "run_id": run.id,
            "score_material": sc["material"] or 0.0, "score_quantity": sc["quantity"] or 0.0,
            "score_distance": sc["distance"] if sc["distance"] is not None else 0.0,
            "score_date": sc["date"] if sc["date"] is not None else 0.0,
            "score_eco": sc["eco"] if sc["eco"] is not None else 0.0,
            "score_precedent": sc["precedent"] if sc["precedent"] is not None else 0.0,
            "available_scores": ",".join(k for k, v in sc.items() if v is not None),
            "final_score": result["final"],
            "quantity_kg": qty, "distance_km": result["distance"] or 0.0,
            "explanation": self._explain(s, n, result, qty, weights, co2),
            **co2,
        }

    def _explain(self, s, n, result, qty, weights, co2):
        sc, used = result["scores"], result["used"]
        labels = {
            "material": "matiere", "quantity": "quantite", "distance": "distance",
            "date": "disponibilite", "eco": "impact", "precedent": "precedents reels",
        }
        lines = [
            "Score global %.2f. %s (%.0f kg) pourrait couvrir le besoin en %s (%.0f kg) : "
            "%.0f kg seraient attribues." % (
                result["final"], s.material_id.name, s.quantity_kg, n.material_id.name, n.quantity_kg, qty),
            "Matiere %.2f (%s)." % (sc["material"], result["mat_source"]),
            "Quantite %.2f : %.0f %% du besoin couvert par l'offre." % (sc["quantity"], 100 * sc["quantity"]),
        ]
        if sc["distance"] is not None:
            lines.append("Distance %.2f (%s)." % (sc["distance"], scoring.distance_band(result["distance"])))
        if sc["date"] is not None:
            lines.append("Disponibilite %.2f : %.0f %% de la fenetre de besoin couverte." % (
                sc["date"], 100 * sc["date"]))
        if sc["eco"] is not None:
            lines.append(
                "Impact %.2f : CO2 net evite estime entre %.0f et %.0f kg (valeur typique %.0f kg)%s." % (
                    sc["eco"], co2["co2_low"], co2["co2_high"], co2["co2_typical"],
                    "" if co2["co2_validated"] else ", facteurs a valider"))
        if sc["precedent"] is not None:
            cited = "; ".join(
                "%s (%s) : %s, similarite %.0f %%" % (ex["label"], ex["country"] or "pays non precise", ex["waste"] or
                                                      "dechet", 100 * w)
                for w, ex in result["prec_evidence"][:2])
            lines.append("Precedents reels %.2f : des echanges documentes de filieres proches existent (%s)." % (
                sc["precedent"], cited))
        ignored = [labels[k] for k, v in sc.items() if v is None]
        if ignored:
            lines.append("Non pris en compte faute de donnees : %s." % ", ".join(ignored))
        weights_txt = ", ".join("%s %.0f %%" % (labels[k], 100 * w) for k, w in used.items())
        lines.append("Poids effectifs : %s." % weights_txt)
        for note in result["notes"]:
            lines.append("Remarque : %s." % note)
        return "\n".join(lines)

"""API JSON v1 pour les ERP et applications des entreprises membres.

Authentification : cle d'API Odoo de l'utilisateur portail (Mon compte > Securite > Cles d'API),
transmise en `Authorization: Bearer <clé>`. Les droits sont ceux de l'utilisateur : memes regles
d'enregistrement, memes champs d'identite masques et memes niveaux de divulgation que le portail.
"""
import json
import logging

from odoo import http
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.http import request

from .portal import LISTING_MODELS, EcoSymbioPortal

API = "/ecosymbio/api/v1"
CRITERIA = ("material", "quantity", "distance", "date", "eco", "precedent")   # cles stables du contrat d'API
_logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _json(data, status=200):
    resp = request.make_response(json.dumps(data, default=str, ensure_ascii=False), headers=[
        ("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store")])
    resp.status_code = status
    return resp


_with_status = _json


def api(func):
    """Authentifie par cle d'API, verifie l'appartenance et traduit les erreurs en JSON."""
    def wrapper(self, *args, **kwargs):
        try:
            if not request.db:
                raise ApiError(503, "Aucune base de données sélectionnée : le serveur doit n'exposer qu'une base "
                                    "(option dbfilter d'Odoo).")
            header = request.httprequest.headers.get("Authorization", "")
            if not header.lower().startswith("bearer ") or not header[7:].strip():
                raise ApiError(401, "Clé d'API manquante : en-tête Authorization: Bearer <clé>.")
            uid = request.env["res.users.apikeys"]._check_credentials(scope="rpc", key=header[7:].strip())
            if not uid:
                raise ApiError(401, "Clé d'API invalide ou expirée.")
            request.update_env(user=uid)
            user = request.env.user
            if user._is_internal() or not user.partner_id.commercial_partner_id.sudo().ecosymbio_member:
                raise ApiError(403, "Ce compte n'est pas rattaché à une entreprise membre.")
            return func(self, *args, **kwargs)
        except ApiError as exc:
            return _with_status({"error": exc.message}, exc.status)
        except (AccessError, MissingError) as exc:
            _logger.info("API refusée : %s", exc)
            return _with_status({"error": "Introuvable."}, 404)
        except (ValidationError, UserError) as exc:
            return _with_status({"error": str(exc)}, 422)
    wrapper.__name__ = func.__name__
    return wrapper


def _body():
    try:
        return json.loads(request.httprequest.get_data() or b"null")
    except ValueError:
        raise ApiError(400, "Corps JSON invalide.")


def _listing(rec, kind):
    out = {
        "id": rec.id, "kind": kind, "reference": rec.reference, "external_ref": rec.external_ref or None,
        "material": rec.material_id.code or rec.material_id.name, "quantity": rec.quantity, "unit": rec.unit,
        "date_from": rec.date_from, "date_to": rec.date_to, "state": rec.state,
    }
    if kind == "surplus":
        out.update(min_lot_kg=rec.min_lot_kg, unit_price=rec.unit_price, available_kg=rec.available_kg)
    else:
        out.update(max_distance_km=rec.max_distance_km, max_price_per_kg=rec.max_price_per_kg,
                   accept_hazardous=rec.accept_hazardous)
    return out


def _exchange(trx):
    row = EcoSymbioPortal._trx_row(trx)
    return {
        "id": row["id"], "name": row["name"], "material": row["material"], "quantity_kg": row["quantity"],
        "state": row["state"], "counterpart": row["counterpart"],
        "i_confirmed": row["my_confirmed"], "they_confirmed": row["their_confirmed"],
        "can_confirm": row["can_confirm"],
        "co2e_kg": {"low": row["co2"][0], "typical": row["co2"][1], "high": row["co2"][2]},
        "planned": row["planned"], "done": row["done"],
    }


def _opportunity(match):
    row = EcoSymbioPortal._match_row(match)
    return {
        "id": row["id"], "name": row["name"], "state": row["state"], "material": row["material"],
        "need_material": row["need_material"], "quantity_kg": row["quantity"], "distance_band": row["distance_band"],
        "score": row["score"],
        "score_detail": {k: v for k, (_label, v) in zip(CRITERIA, row["scores"])},
        "criteria_used": [k for k, used in zip(CRITERIA, row["score_used"]) if used],
        "explanation": row["explanation"],
        "co2e_kg": {"low": row["co2"][0], "typical": row["co2"][1], "high": row["co2"][2]},
        "disclosure_level": int(row["level"]), "counterpart": row["counterpart"], "contact": row["contact"] or None,
        "my_side": row["my_side"], "my_state": match.my_state, "their_state": match.their_state,
        "allowed_decisions": [a[0] for a in row["answers"]],
    }


class EcoSymbioApi(http.Controller):
    @http.route(f"{API}/materials", type="http", auth="none", methods=["GET"], csrf=False)
    @api
    def materials(self, **kw):
        mats = request.env["ecosymbio.material"].search([])
        return _json([{"code": m.code, "name": m.name, "category": m.category_id.display_name,
                       "hazardous": m.hazardous} for m in mats])

    @http.route(f"{API}/<any(surplus,need):kind>", type="http", auth="none", methods=["GET"], csrf=False)
    @api
    def list_listings(self, kind, **kw):
        records = request.env[LISTING_MODELS[kind]].search([])
        return _json([_listing(r, kind) for r in records])

    @http.route(f"{API}/<any(surplus,need):kind>", type="http", auth="none", methods=["POST"], csrf=False)
    @api
    def import_listings(self, kind, **kw):
        """Cree ou met a jour des annonces : un objet ou une liste d'objets ; ?publish=1 pour publier."""
        payload = _body()
        if payload is None:
            raise ApiError(400, "Corps JSON requis.")
        service = request.env["ecosymbio.import"]
        rows = service.validate(kind, service.read_json(payload))
        company = request.env.user.partner_id.commercial_partner_id
        rows = service.commit(kind, company, rows, publish=kw.get("publish") in ("1", "true"))
        results = [{
            "index": r["line"], "status": r["status"], "errors": r["errors"],
            "id": r["record"].id if r.get("record") else None,
            "reference": r["record"].reference if r.get("record") else None,
        } for r in rows]
        ok = all(r["status"] != "error" for r in results)
        return _with_status({"ok": ok, "results": results}, 200 if ok else 207)

    @http.route(f"{API}/opportunities", type="http", auth="none", methods=["GET"], csrf=False)
    @api
    def opportunities(self, **kw):
        matches = request.env["ecosymbio.match"].search([("state", "!=", "expired")])
        return _json([_opportunity(m) for m in matches])

    @http.route(f"{API}/opportunities/<int:match_id>", type="http", auth="none", methods=["GET"], csrf=False)
    @api
    def opportunity(self, match_id, **kw):
        match = request.env["ecosymbio.match"].browse(match_id)
        match.check_access_rule("read")
        return _json(_opportunity(match))

    @http.route(f"{API}/opportunities/<int:match_id>/respond", type="http", auth="none", methods=["POST"], csrf=False)
    @api
    def respond(self, match_id, **kw):
        match = request.env["ecosymbio.match"].browse(match_id)
        match.check_access_rule("read")
        decision = (_body() or {}).get("decision")
        if decision not in ("interested", "accepted", "refused"):
            raise ApiError(422, "decision doit valoir interested, accepted ou refused.")
        match.action_respond(decision)
        return _json(_opportunity(match))

    @http.route(f"{API}/me/summary", type="http", auth="none", methods=["GET"], csrf=False)
    @api
    def my_summary(self, **kw):
        """Tableau de bord de l'entreprise de la cle : impact, resilience de ses flux, alertes (sans identites)."""
        company = request.env.user.partner_id.commercial_partner_id
        data = request.env["ecosymbio.dashboard"].sudo()._company_summary(company)
        open_matches = request.env["ecosymbio.match"].search([("state", "in", ("proposed", "interested"))])
        return _json({
            "realised_12_months": {"kg": data["realised_12m"]["kg"],
                                   "co2e_kg_typical": data["realised_12m"]["co2_typical"]},
            "monthly": [{"month": m["month"], "kg": m["kg"], "co2e_kg_typical": m["co2"]} for m in data["months"]],
            "open_opportunities": {"count": len(open_matches),
                                   "awaiting_my_answer": len(open_matches.filtered(lambda m: m.my_state == "pending")),
                                   "co2e_kg_typical_at_stake": sum(open_matches.mapped("co2_typical"))},
            "supply_streams": [{k: r[k] for k in ("material", "kg", "n_current", "n_backup", "status")}
                               for r in data["supply"]],
            "outlet_streams": [{k: r[k] for k in ("material", "kg", "n_current", "n_backup", "status")}
                               for r in data["outlets"]],
            "needs_without_offer": [{"reference": e["reference"], "material": e["material"], "kg": e["kg"]}
                                    for e in data["orphan_needs"]],
            "expiring_surplus_without_taker": [{"reference": e["reference"], "material": e["material"], "kg": e["kg"],
                                                "date_to": e["date_to"]} for e in data["expiring"]],
            "benchmark": data["benchmark"] and {"tier": data["benchmark"]["tier"], "peers": data["benchmark"]["peers"],
                                                "network_median_co2e_kg": data["benchmark"]["median"]},
            "note": "CO2e : estimations (facteurs DESNZ 2026), pas une analyse de cycle de vie. Statuts de flux : "
                    "secure = au moins deux partenaires, backed = un seul mais une offre de secours publiée, "
                    "fragile = un seul sans secours.",
        })

    @http.route(f"{API}/exchanges", type="http", auth="none", methods=["GET"], csrf=False)
    @api
    def exchanges(self, **kw):
        return _json([_exchange(t) for t in request.env["ecosymbio.transaction"].search([])])

    @http.route(f"{API}/exchanges/<int:trx_id>/confirm", type="http", auth="none", methods=["POST"], csrf=False)
    @api
    def confirm_exchange(self, trx_id, **kw):
        """Confirme, pour l'entreprise de la cle, que l'echange a eu lieu (realise quand les deux ont confirme)."""
        trx = request.env["ecosymbio.transaction"].browse(trx_id)
        trx.check_access_rule("read")
        trx.action_confirm()
        return _json(_exchange(trx))

"""Portail entreprise EcoSymbio.

Principes de securite :
- l'entreprise est toujours deduite de l'utilisateur connecte, jamais d'un parametre de la requete ;
- les lectures passent par l'environnement de l'utilisateur : droits par modele, regles par
  enregistrement et protection par champ s'appliquent ;
- les gabarits ne recoivent que des dictionnaires de champs choisis explicitement ;
- les actions engageantes (reponse, confirmation) passent par des methodes qui reverifient l'appartenance.
"""
import csv
import functools
import io

from werkzeug.exceptions import NotFound

from odoo import _, http
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal

LISTING_MODELS = {"surplus": "ecosymbio.surplus", "need": "ecosymbio.need"}
LISTING_STATES = {
    "draft": ("Brouillon", "secondary"), "active": ("Publiée", "success"), "matched": ("Engagée", "info"),
    "closed": ("Clôturée", "dark"), "cancelled": ("Annulée", "danger"),
}
MATCH_STATES = {
    "proposed": ("Proposée", "secondary"), "interested": ("Intérêt exprimé", "info"),
    "agreed": ("Accord conclu", "success"), "refused": ("Refusée", "danger"), "expired": ("Expirée", "dark"),
}
PARTY_STATES = {"pending": "Sans réponse", "interested": "Intéressée", "accepted": "D'accord", "refused": "A refusé"}
TRX_STATES = {"planned": ("Prévu", "info"), "done": ("Réalisé", "success"), "cancelled": ("Annulé", "danger")}
LEVELS = {"0": "Anonyme", "1": "Profil sectoriel", "2": "Identité complète"}
NEXT_ANSWERS = {
    "pending": ("interested", "accepted", "refused"),
    "interested": ("accepted", "refused"),
    "accepted": ("refused",),
    "refused": (),
}
ANSWER_LABELS = {
    "interested": ("Je suis intéressé", "btn-outline-primary"),
    "accepted": ("J'accepte l'échange", "btn-success"),
    "refused": ("Je refuse", "btn-outline-danger"),
}


class NotMember(Exception):
    """Compte non rattache a une entreprise membre."""


def _guard(func):
    """404 (la page n'existe pas pour ce compte) mais avec une explication lisible."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except NotMember:
            user = request.env.user
            return request.render("ecosymbio_ai.portal_not_member", {
                "login": user.login, "is_internal": user._is_internal(),
            }, status=404)
    return wrapper


def _float(value, default=0.0):
    try:
        return float(str(value).replace(",", ".")) if value not in (None, "") else default
    except ValueError:
        raise ValidationError(_("Valeur numérique invalide : %s", value))


class EcoSymbioPortal(CustomerPortal):
    # ------------------------------------------------------------------ helpers

    def _company(self):
        """Entreprise membre de l'utilisateur connecte, sinon 404 (la page n'existe pas pour lui)."""
        company = request.env.user.partner_id.commercial_partner_id
        if not company.sudo().ecosymbio_member:
            raise NotMember()
        return company

    def _listing(self, kind, record_id):
        model = LISTING_MODELS.get(kind)
        if not model:
            raise NotFound()
        record = request.env[model].browse(record_id)
        if not record.exists():
            raise NotFound()
        try:
            record.check_access_rule("read")
        except (AccessError, MissingError):
            raise NotFound()
        return record

    def _match(self, match_id):
        match = request.env["ecosymbio.match"].browse(match_id)
        if not match.exists():
            raise NotFound()
        try:
            match.check_access_rule("read")
        except (AccessError, MissingError):
            raise NotFound()
        return match

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "ecosymbio_count" in counters:
            company = request.env.user.partner_id.commercial_partner_id
            values["ecosymbio_count"] = (
                request.env["ecosymbio.match"].search_count([("state", "in", ("proposed", "interested"))])
                if company.sudo().ecosymbio_member else 0
            )
        return values

    @staticmethod
    def _listing_row(rec, kind):
        label, color = LISTING_STATES[rec.state]
        return {
            "id": rec.id, "kind": kind, "reference": rec.reference, "material": rec.material_id.name,
            "quantity": rec.quantity, "unit": rec.unit, "date_from": rec.date_from, "date_to": rec.date_to,
            "state": rec.state, "state_label": label, "state_color": color,
            "editable": rec.state in ("draft",), "publishable": rec.state in ("draft", "cancelled"),
            "cancellable": rec.state in ("draft", "active"),
        }

    @staticmethod
    def _match_row(match):
        """Champs autorises uniquement : jamais d'identite hors du niveau de divulgation."""
        state_label, state_color = MATCH_STATES[match.state]
        answers = [] if match.state in ("refused", "expired") else list(NEXT_ANSWERS.get(match.my_state, ()))
        return {
            "id": match.id, "name": match.name, "material": match.material_id.name,
            "need_material": match.need_material_id.name, "quantity": match.quantity_kg,
            "distance_band": match.distance_band, "score": match.final_score,
            "scores": [
                ("Matière", match.score_material), ("Quantité", match.score_quantity),
                ("Distance", match.score_distance), ("Disponibilité", match.score_date), ("Impact", match.score_eco),
                ("Précédents réels", match.score_precedent),
            ],
            "used_scores": (match.available_scores or "").split(","),
            "score_used": [k in (match.available_scores or "").split(",")
                           for k in ("material", "quantity", "distance", "date", "eco", "precedent")],
            "robust": (match.robustness_share, match.robustness_low, match.robustness_high),
            "explanation": match.explanation, "co2": (match.co2_low, match.co2_typical, match.co2_high),
            "co2_validated": match.co2_validated, "state": match.state, "state_label": state_label,
            "state_color": state_color, "level": match.disclosure_level, "level_label": LEVELS[match.disclosure_level],
            "counterpart": match.counterpart_label, "counterpart_name": match.counterpart_name,
            "contact": match.counterpart_contact, "my_side": match.my_side,
            "my_state": PARTY_STATES.get(match.my_state, ""), "my_state_key": match.my_state,
            "their_state": PARTY_STATES.get(match.their_state, ""),
            "answers": [(a, ANSWER_LABELS[a][0], ANSWER_LABELS[a][1]) for a in answers],
        }

    @staticmethod
    def _trx_row(trx):
        state_label, state_color = TRX_STATES[trx.state]
        return {
            "id": trx.id, "name": trx.name, "material": trx.material_id.name, "quantity": trx.quantity_kg,
            "price": trx.price_total, "state": trx.state, "state_label": state_label, "state_color": state_color,
            "planned": trx.date_planned, "done": trx.date_done, "co2": (trx.co2_low, trx.co2_typical, trx.co2_high),
            "co2_validated": trx.co2_validated, "counterpart": trx.counterpart_label,
            "my_confirmed": trx.my_confirmed, "their_confirmed": trx.their_confirmed,
            "can_confirm": trx.state == "planned" and not trx.my_confirmed,
        }

    def _render(self, template, **values):
        values.setdefault("page_name", "ecosymbio")
        return request.render(template, values)

    # ---------------------------------------------------------------- dashboard

    @http.route("/my/ecosymbio", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_dashboard(self, **kw):
        company = self._company()
        env = request.env
        done = env["ecosymbio.transaction"].search([("state", "=", "done")])
        planned = env["ecosymbio.transaction"].search([("state", "=", "planned")])
        # ce qui attend une action de cette entreprise : repondre a une opportunite, confirmer un echange
        open_matches = env["ecosymbio.match"].search(
            [("state", "in", ("proposed", "interested"))], order="final_score desc")
        todo_matches = open_matches.filtered(lambda m: m.my_state == "pending")
        todo_trx = planned.filtered(lambda t: not t.my_confirmed)
        return self._render("ecosymbio_ai.portal_dashboard", **{
            "company": company.name, "page_name": "ecosymbio_dashboard",
            "n_surplus": env["ecosymbio.surplus"].search_count([("state", "=", "active")]),
            "n_need": env["ecosymbio.need"].search_count([("state", "=", "active")]),
            "n_open": env["ecosymbio.match"].search_count([("state", "in", ("proposed", "interested"))]),
            "n_agreed": len(planned),
            "waste_kg": sum(done.mapped("waste_avoided_kg")), "value": sum(done.mapped("value_recovered")),
            "co2": (sum(done.mapped("co2_low")), sum(done.mapped("co2_typical")), sum(done.mapped("co2_high"))),
            "n_done": len(done),
            "co2_planned": sum(planned.mapped("co2_typical")),
            "todo_matches": [self._match_row(m) for m in todo_matches],
            "todo_trx": [self._trx_row(t) for t in todo_trx],
            "at_stake": sum(open_matches.mapped("co2_typical")),
            **request.env["ecosymbio.dashboard"].sudo()._company_summary(company),
        })

    # ----------------------------------------------------------------- listings

    @http.route("/my/ecosymbio/listings", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_listings(self, **kw):
        self._company()
        env = request.env
        return self._render(
            "ecosymbio_ai.portal_listings", page_name="ecosymbio_listings",
            surpluses=[self._listing_row(r, "surplus") for r in env["ecosymbio.surplus"].search([])],
            needs=[self._listing_row(r, "need") for r in env["ecosymbio.need"].search([])],
        )

    def _listing_form(self, kind, record=None, values=None, error=None):
        materials = request.env["ecosymbio.material"].search([])
        return self._render(
            "ecosymbio_ai.portal_listing_form", page_name="ecosymbio_listings", kind=kind,
            record=record, values=values or {}, error=error,
            materials=[(m.id, m.name, m.category_id.complete_name, m.hazardous) for m in materials],
        )

    @http.route("/my/ecosymbio/<string:kind>/new", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_listing_new(self, kind, **kw):
        self._company()
        if kind not in LISTING_MODELS:
            raise NotFound()
        return self._listing_form(kind)

    @http.route("/my/ecosymbio/<string:kind>/<int:record_id>", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_listing_edit(self, kind, record_id, **kw):
        self._company()
        record = self._listing(kind, record_id)
        if record.state != "draft":
            return request.redirect("/my/ecosymbio/listings")
        return self._listing_form(kind, record=record, values=self._form_values(record, kind))

    @staticmethod
    def _form_values(record, kind):
        values = {
            "material_id": record.material_id.id, "quantity": record.quantity, "unit": record.unit,
            "date_from": record.date_from or "", "date_to": record.date_to or "", "recurrence": record.recurrence,
            "max_disclosure": record.max_disclosure, "note": record.note or "",
        }
        if kind == "surplus":
            values.update(min_lot_kg=record.min_lot_kg, unit_price=record.unit_price)
        else:
            values.update(max_distance_km=record.max_distance_km, max_price_per_kg=record.max_price_per_kg,
                          accept_hazardous=record.accept_hazardous)
        return values

    @http.route("/my/ecosymbio/<string:kind>/save", type="http", auth="user", methods=["POST"], website=True)
    @_guard
    def ecosymbio_listing_save(self, kind, record_id=None, publish=None, **post):
        company = self._company()
        if kind not in LISTING_MODELS:
            raise NotFound()
        Model = request.env[LISTING_MODELS[kind]]
        record = self._listing(kind, int(record_id)) if record_id else Model
        if record and record.state != "draft":
            raise NotFound()
        try:
            vals = {
                "material_id": int(post.get("material_id") or 0), "quantity": _float(post.get("quantity")),
                "unit": post.get("unit") if post.get("unit") in ("kg", "t") else "kg",
                "date_from": post.get("date_from") or False, "date_to": post.get("date_to") or False,
                "recurrence": post.get("recurrence") if post.get("recurrence") in
                ("none", "weekly", "monthly", "yearly") else "none",
                "max_disclosure": post.get("max_disclosure") if post.get("max_disclosure") in ("0", "1", "2") else "2",
                "note": (post.get("note") or "")[:500],
            }
            if not vals["material_id"] or not request.env["ecosymbio.material"].browse(vals["material_id"]).exists():
                raise ValidationError(_("Choisissez une matière du catalogue."))
            if kind == "surplus":
                vals.update(min_lot_kg=_float(post.get("min_lot_kg")), unit_price=_float(post.get("unit_price")))
            else:
                vals.update(
                    max_distance_km=_float(post.get("max_distance_km")),
                    max_price_per_kg=_float(post.get("max_price_per_kg")),
                    accept_hazardous=bool(post.get("accept_hazardous")),
                )
            if record:
                record.write(vals)
            else:
                # l'entreprise vient de l'utilisateur connecte, jamais du formulaire
                record = Model.create(dict(vals, partner_id=company.id, state="draft"))
            if publish:
                record.action_publish()
        except (ValidationError, UserError, ValueError) as exc:
            return self._listing_form(kind, record=record or None, values=post, error=str(exc))
        return request.redirect("/my/ecosymbio/listings")

    @http.route("/my/ecosymbio/<string:kind>/<int:record_id>/action", type="http", auth="user",
                methods=["POST"], website=True)
    @_guard
    def ecosymbio_listing_action(self, kind, record_id, action=None, **kw):
        self._company()
        record = self._listing(kind, record_id)
        methods = {"publish": record.action_publish, "cancel": record.action_cancel, "draft": record.action_reset_draft}
        if action not in methods:
            raise NotFound()
        allowed = {
            "publish": record.state in ("draft", "cancelled"), "cancel": record.state in ("draft", "active"),
            "draft": record.state == "cancelled",
        }
        if allowed[action]:
            methods[action]()
        return request.redirect("/my/ecosymbio/listings")

    # ------------------------------------------------------------------- import

    IMPORT_COLUMNS = {
        "surplus": ["external_ref", "material", "quantity", "unit", "date_from", "date_to", "recurrence",
                    "min_lot_kg", "unit_price", "max_disclosure", "note"],
        "need": ["external_ref", "material", "quantity", "unit", "date_from", "date_to", "recurrence",
                 "max_distance_km", "max_price_per_kg", "accept_hazardous", "max_disclosure", "note"],
    }

    @http.route("/my/ecosymbio/import", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_import(self, **kw):
        self._company()
        return self._render("ecosymbio_ai.portal_import", page_name="ecosymbio_listings",
                            materials=request.env["ecosymbio.material"].search([]))

    @http.route("/my/ecosymbio/import/template/<string:kind>", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_import_template(self, kind, **kw):
        self._company()
        kind = kind.removesuffix(".csv")
        if kind not in LISTING_MODELS:
            raise NotFound()
        codes = [m.code for m in request.env["ecosymbio.material"].search([("code", "!=", False)], limit=2)]
        columns = self.IMPORT_COLUMNS[kind]
        sample = {"external_ref": "ERP-0001", "material": codes[0] if codes else "COTTON_SCRAP", "quantity": "500",
                  "unit": "kg", "date_from": "2026-12-01", "date_to": "2027-03-31", "recurrence": "none",
                  "min_lot_kg": "100", "unit_price": "0", "max_distance_km": "150", "max_price_per_kg": "0",
                  "accept_hazardous": "non", "max_disclosure": "2", "note": ""}
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";")
        writer.writerow(columns)
        writer.writerow([sample[c] for c in columns])
        return request.make_response("\ufeff" + out.getvalue(), headers=[
            ("Content-Type", "text/csv; charset=utf-8"),
            ("Content-Disposition", f"attachment; filename=ecosymbio_{kind}_modele.csv"),
        ])

    def _import_rows(self, kind, text):
        service = request.env["ecosymbio.import"]
        return service.validate(kind, service.read_csv(text))

    @staticmethod
    def _import_row_view(row):
        vals = row.get("vals") or {}
        return {
            "line": row["line"], "errors": row["errors"], "status": row.get("status"),
            "material": request.env["ecosymbio.material"].browse(vals["material_id"]).name if vals else "",
            "quantity": f"{vals['quantity']:g} {vals['unit']}" if vals else "",
            "reference": row["record"].reference if row.get("record") else "",
            "external_ref": vals.get("external_ref") or "",
        }

    @http.route("/my/ecosymbio/import/preview", type="http", auth="user", methods=["POST"], website=True)
    @_guard
    def ecosymbio_import_preview(self, kind=None, publish=None, **post):
        self._company()
        if kind not in LISTING_MODELS:
            raise NotFound()
        upload = request.httprequest.files.get("file")
        try:
            if not upload or not upload.filename:
                raise ValidationError(_("Choisissez un fichier CSV."))
            text = request.env["ecosymbio.import"].decode(upload.read(1_000_001))
            rows = self._import_rows(kind, text)
        except (ValidationError, UserError) as exc:
            return self._render("ecosymbio_ai.portal_import", page_name="ecosymbio_listings", error=str(exc), kind=kind,
                                materials=request.env["ecosymbio.material"].search([]))
        views = [self._import_row_view(r) for r in rows]
        return self._render("ecosymbio_ai.portal_import_preview", page_name="ecosymbio_listings", kind=kind,
                            rows=views, n_ok=sum(1 for r in rows if not r["errors"]),
                            n_error=sum(1 for r in rows if r["errors"]), payload=text, publish=bool(publish),
                            filename=upload.filename)

    @http.route("/my/ecosymbio/import/confirm", type="http", auth="user", methods=["POST"], website=True)
    @_guard
    def ecosymbio_import_confirm(self, kind=None, payload=None, publish=None, **post):
        company = self._company()
        if kind not in LISTING_MODELS or not payload:
            raise NotFound()
        try:
            rows = self._import_rows(kind, payload)
        except (ValidationError, UserError) as exc:
            return self._render("ecosymbio_ai.portal_import", page_name="ecosymbio_listings", error=str(exc), kind=kind,
                                materials=request.env["ecosymbio.material"].search([]))
        rows = request.env["ecosymbio.import"].commit(kind, company, rows, publish=bool(publish))
        views = [self._import_row_view(r) for r in rows]
        return self._render("ecosymbio_ai.portal_import_result", page_name="ecosymbio_listings", kind=kind, rows=views,
                            n_created=sum(1 for r in views if r["status"] == "created"),
                            n_updated=sum(1 for r in views if r["status"] == "updated"),
                            n_error=sum(1 for r in views if r["status"] == "error"), published=bool(publish))

    # ------------------------------------------------------------ opportunities

    @http.route("/my/ecosymbio/opportunities", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_opportunities(self, **kw):
        self._company()
        matches = request.env["ecosymbio.match"].search([("state", "!=", "expired")])
        return self._render(
            "ecosymbio_ai.portal_opportunities", page_name="ecosymbio_opportunities",
            matches=[self._match_row(m) for m in matches],
        )

    @http.route("/my/ecosymbio/opportunity/<int:match_id>", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_opportunity(self, match_id, **kw):
        self._company()
        match = self._match(match_id)
        diversifies = None
        if match.my_side == "receiver" and match.state in ("proposed", "interested"):
            diversifies = request.env["ecosymbio.resilience"].sudo()._diversification(match)
        return self._render(
            "ecosymbio_ai.portal_opportunity", page_name="ecosymbio_opportunities", match=self._match_row(match),
            error=kw.get("error"), diversifies=diversifies,
        )

    @http.route("/my/ecosymbio/opportunity/<int:match_id>/respond", type="http", auth="user",
                methods=["POST"], website=True)
    @_guard
    def ecosymbio_respond(self, match_id, decision=None, **kw):
        self._company()
        match = self._match(match_id)
        try:
            match.action_respond(decision)
        except (UserError, AccessError) as exc:
            return request.redirect("/my/ecosymbio/opportunity/%s?error=%s" % (match_id, str(exc)[:200]))
        return request.redirect("/my/ecosymbio/opportunity/%s" % match_id)

    # ---------------------------------------------------------------- exchanges

    @http.route("/my/ecosymbio/exchanges", type="http", auth="user", website=True)
    @_guard
    def ecosymbio_exchanges(self, **kw):
        self._company()
        transactions = request.env["ecosymbio.transaction"].search([])
        return self._render(
            "ecosymbio_ai.portal_exchanges", page_name="ecosymbio_exchanges",
            transactions=[self._trx_row(t) for t in transactions],
        )

    @http.route("/my/ecosymbio/exchange/<int:trx_id>/confirm", type="http", auth="user", methods=["POST"],
                website=True)
    @_guard
    def ecosymbio_exchange_confirm(self, trx_id, **kw):
        self._company()
        trx = request.env["ecosymbio.transaction"].browse(trx_id)
        if not trx.exists():
            raise NotFound()
        try:
            trx.check_access_rule("read")
            trx.action_confirm()
        except (AccessError, MissingError):
            raise NotFound()
        except UserError:
            pass
        return request.redirect("/my/ecosymbio/exchanges")

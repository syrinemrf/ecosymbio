"""Import d'annonces depuis un fichier CSV ou un JSON (ERP externes).

Meme logique pour le portail (fichier avec apercu avant validation) et pour l'API JSON : une ligne est
validee en entier avant toute ecriture, les erreurs sont rendues ligne par ligne, et la reimportation d'un
fichier est idempotente grace a la reference externe (cle de l'ERP de l'entreprise).
"""
import csv
import io
import re
import unicodedata
from datetime import date, datetime

from odoo import _, api, models
from odoo.exceptions import ValidationError

MAX_BYTES = 1_000_000
MAX_ROWS = 1000

# alias d'en-tetes (sans accents, minuscules, espaces -> _) vers le nom de champ
ALIASES = {
    "material": "material", "matiere": "material", "code_matiere": "material",
    "quantity": "quantity", "quantite": "quantity",
    "unit": "unit", "unite": "unit",
    "date_from": "date_from", "date_debut": "date_from", "debut": "date_from", "disponible_a_partir_du": "date_from",
    "date_to": "date_to", "date_fin": "date_to", "fin": "date_to", "echeance": "date_to", "jusqu_au": "date_to",
    "recurrence": "recurrence",
    "min_lot_kg": "min_lot_kg", "lot_minimum_kg": "min_lot_kg", "lot_minimum": "min_lot_kg",
    "unit_price": "unit_price", "prix_par_kg": "unit_price", "prix": "unit_price",
    "max_distance_km": "max_distance_km", "distance_max_km": "max_distance_km",
    "distance_maximale_km": "max_distance_km",
    "max_price_per_kg": "max_price_per_kg", "prix_max_par_kg": "max_price_per_kg",
    "prix_maximal_par_kg": "max_price_per_kg",
    "accept_hazardous": "accept_hazardous", "accepte_dangereux": "accept_hazardous",
    "max_disclosure": "max_disclosure", "divulgation_max": "max_disclosure", "divulgation": "max_disclosure",
    "note": "note", "commentaire": "note",
    "external_ref": "external_ref", "reference_externe": "external_ref", "ref": "external_ref",
}
SURPLUS_ONLY = {"min_lot_kg", "unit_price"}
NEED_ONLY = {"max_distance_km", "max_price_per_kg", "accept_hazardous"}
UNIT_WORDS = {"kg": "kg", "kilo": "kg", "kilos": "kg", "kilogramme": "kg", "kilogrammes": "kg",
              "t": "t", "tonne": "t", "tonnes": "t", "ton": "t"}
RECURRENCE_WORDS = {
    "none": "none", "ponctuel": "none", "unique": "none", "one-off": "none", "": "none",
    "weekly": "weekly", "hebdomadaire": "weekly", "monthly": "monthly", "mensuel": "monthly",
    "yearly": "yearly", "annuel": "yearly",
}
DISCLOSURE_WORDS = {
    "0": "0", "anonyme": "0", "anonymous": "0", "1": "1", "profil": "1", "profile": "1", "2": "2",
    "identite": "2", "identity": "2", "": "2",
}
TRUE_WORDS = {"1", "true", "vrai", "oui", "yes", "o", "y", "x"}
FALSE_WORDS = {"0", "false", "faux", "non", "no", "n", ""}


def _norm(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _num(value, label):
    text = str(value if value is not None else "").strip().replace(" ", "").replace(",", ".")
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        raise ValidationError(_("%(label)s : nombre invalide (%(value)s)", label=label, value=value))


def _date(value, label):
    if isinstance(value, (date, datetime)):
        return value if isinstance(value, date) and not isinstance(value, datetime) else value.date()
    text = str(value or "").strip()
    if not text:
        return False
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValidationError(_("%(label)s : date invalide (%(value)s), format attendu AAAA-MM-JJ ou JJ/MM/AAAA",
                            label=label, value=value))


class ListingImport(models.AbstractModel):
    _name = "ecosymbio.import"
    _description = "Listing import service (CSV / JSON)"

    # ------------------------------------------------------------------ lecture

    @api.model
    def decode(self, raw):
        if len(raw) > MAX_BYTES:
            raise ValidationError(_("Fichier trop volumineux (maximum %s Ko).", MAX_BYTES // 1000))
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValidationError(_("Encodage du fichier non reconnu : utilisez UTF-8."))

    @api.model
    def read_csv(self, text):
        """Liste de dictionnaires {champ: texte} ; delimiteur ; , ou tabulation detecte."""
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.reader(io.StringIO(text), dialect)
        rows = [r for r in reader if any(c.strip() for c in r)]
        if not rows:
            raise ValidationError(_("Le fichier est vide."))
        header = [ALIASES.get(_norm(h)) for h in rows[0]]
        if "material" not in header or "quantity" not in header:
            raise ValidationError(_("Colonnes obligatoires manquantes : material (matiere) et quantity (quantite)."))
        if len(rows) - 1 > MAX_ROWS:
            raise ValidationError(_("Trop de lignes (maximum %s).", MAX_ROWS))
        out = []
        for i, row in enumerate(rows[1:], start=2):
            data = {name: (row[j].strip() if j < len(row) else "") for j, name in enumerate(header) if name}
            out.append({"line": i, "raw": data})
        return out

    @api.model
    def read_json(self, payload):
        items = payload if isinstance(payload, list) else [payload]
        if len(items) > MAX_ROWS:
            raise ValidationError(_("Trop d'elements (maximum %s).", MAX_ROWS))
        out = []
        for i, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                out.append({"line": i, "raw": None})
                continue
            data = {ALIASES.get(_norm(k)): v for k, v in item.items() if ALIASES.get(_norm(k))}
            out.append({"line": i, "raw": data})
        return out

    # --------------------------------------------------------------- validation

    @api.model
    def _material_index(self):
        index = {}
        for mat in self.env["ecosymbio.material"].search([]):
            if mat.code:
                index[_norm(mat.code)] = mat
            index.setdefault(_norm(mat.name), mat)
        return index

    @api.model
    def validate(self, kind, rows):
        """Ajoute a chaque ligne : vals (si valide) et errors (liste de messages)."""
        index = self._material_index()
        seen = set()
        for row in rows:
            row["errors"], row["vals"] = [], None
            raw = row["raw"]
            if raw is None:
                row["errors"].append(_("Element non valide (objet attendu)."))
                continue
            try:
                vals = self._row_vals(kind, raw, index)
                ref = vals.get("external_ref")
                if ref and ref in seen:
                    raise ValidationError(_("Reference externe en double dans le fichier : %s", ref))
                seen.add(ref)
                row["vals"] = vals
            except ValidationError as exc:
                row["errors"].append(exc.args[0] if exc.args else str(exc))
        return rows

    @api.model
    def _row_vals(self, kind, raw, index):
        filled = {k for k, v in raw.items() if str(v or "").strip()}
        forbidden = (NEED_ONLY if kind == "surplus" else SURPLUS_ONLY) & filled
        if forbidden:
            raise ValidationError(
                _("Colonne(s) non applicable(s) a ce type d'annonce : %s", ", ".join(sorted(forbidden))))
        key = _norm(raw.get("material"))
        material = index.get(key)
        if not key or not material:
            raise ValidationError(
                _("Matiere inconnue : %s (utilisez un code ou un nom du catalogue)", raw.get("material")))
        quantity = _num(raw.get("quantity"), _("Quantite"))
        if quantity <= 0:
            raise ValidationError(_("La quantite doit etre strictement positive."))
        unit = UNIT_WORDS.get(_norm(raw.get("unit")) or "kg")
        if not unit:
            raise ValidationError(_("Unite inconnue : %s (kg ou t)", raw.get("unit")))
        rec_key = _norm(raw.get("recurrence")).replace("_", "-") if raw.get("recurrence") else ""
        recurrence = RECURRENCE_WORDS.get(rec_key)
        if recurrence is None:
            raise ValidationError(_("Recurrence inconnue : %s", raw.get("recurrence")))
        disclosure = DISCLOSURE_WORDS.get(_norm(raw.get("max_disclosure")))
        if disclosure is None:
            raise ValidationError(_("Divulgation inconnue : %s (0, 1 ou 2)", raw.get("max_disclosure")))
        date_from = _date(raw.get("date_from"), _("Date de debut"))
        date_to = _date(raw.get("date_to"), _("Date de fin"))
        if date_from and date_to and date_to < date_from:
            raise ValidationError(_("La date de fin precede la date de debut."))
        vals = {
            "material_id": material.id, "quantity": quantity, "unit": unit, "recurrence": recurrence,
            "max_disclosure": disclosure, "date_from": date_from, "date_to": date_to,
            "note": str(raw.get("note") or "")[:500],
            "external_ref": str(raw.get("external_ref") or "").strip()[:64] or False,
        }
        if kind == "surplus":
            vals.update(min_lot_kg=_num(raw.get("min_lot_kg"), _("Lot minimum")),
                        unit_price=_num(raw.get("unit_price"), _("Prix")))
            if vals["min_lot_kg"] < 0 or vals["unit_price"] < 0:
                raise ValidationError(_("Le lot minimum et le prix ne peuvent pas etre negatifs."))
        else:
            haz = raw.get("accept_hazardous")
            flag = ("1" if haz else "0") if isinstance(haz, bool) else _norm(haz)
            if flag not in TRUE_WORDS | FALSE_WORDS:
                raise ValidationError(
                    _("Valeur oui/non attendue pour accepte_dangereux : %s", raw.get("accept_hazardous")))
            vals.update(max_distance_km=_num(raw.get("max_distance_km"), _("Distance maximale")),
                        max_price_per_kg=_num(raw.get("max_price_per_kg"), _("Prix maximal")),
                        accept_hazardous=flag in TRUE_WORDS)
            if vals["max_distance_km"] < 0 or vals["max_price_per_kg"] < 0:
                raise ValidationError(_("La distance et le prix maximaux ne peuvent pas etre negatifs."))
        return vals

    # ------------------------------------------------------------------ ecriture

    @api.model
    def commit(self, kind, company, rows, publish=False):
        """Cree ou met a jour les lignes valides, au nom de `company` (jamais d'une valeur du fichier).

        Retourne la liste des lignes avec `status` : created, updated, error.
        """
        Model = self.env["ecosymbio.surplus" if kind == "surplus" else "ecosymbio.need"]
        for row in rows:
            row["status"], row["record"] = "error", None
            if row["errors"] or not row["vals"]:
                continue
            vals = dict(row["vals"])
            ref = vals.get("external_ref")
            try:
                with self.env.cr.savepoint():
                    existing = Model
                    if ref:
                        existing = Model.search([("partner_id", "=", company.id), ("external_ref", "=", ref)], limit=1)
                    if existing:
                        if existing.state not in ("draft", "active", "cancelled"):
                            raise ValidationError(_("L'annonce %s ne peut plus etre modifiee.", existing.reference))
                        existing.write(vals)
                        record, row["status"] = existing, "updated"
                    else:
                        record = Model.create(dict(vals, partner_id=company.id, state="draft"))
                        row["status"] = "created"
                    if publish and record.state in ("draft", "cancelled"):
                        record.action_publish()
                    row["record"] = record
            except ValidationError as exc:
                row["status"], row["errors"] = "error", [exc.args[0] if exc.args else str(exc)]
        return rows

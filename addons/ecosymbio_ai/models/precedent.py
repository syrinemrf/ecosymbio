"""Echanges de symbiose industrielle reels, issus de la bibliotheque MAESTRI (donnees ouvertes).

Source : Evans, Benedetti, Holgado (2017), "Library of Industrial Symbiosis case studies and linked exchanges",
Apollo - University of Cambridge Repository, DOI 10.17863/CAM.12608, licence CC BY-SA 4.0. Les lignes sont reprises
sans modification (scripts/build_precedents.py ne fait que normaliser les codes). Ces precedents sont des donnees
publiques de litterature : ils ne contiennent aucune information sur les membres de la plateforme.
"""
import csv
import io

from odoo import api, fields, models
from odoo.tools import file_open

DATA_FILE = "ecosymbio_ai/data/precedents.csv"

# Codes de la liste europeenne des dechets (decision 2000/532/CE) retenus pour les matieres du catalogue.
# Une matiere sans code est un produit, ou une classification incertaine : le critere est alors ignore.
MATERIAL_EWC = {
    "COTTON_SCRAP": "040222", "WOOL_SCRAP": "040222", "POLYESTER_SCRAP": "040222", "MIXED_FABRIC": "040222",
    "PET_FLAKES": "150102", "PE_FILM": "150102", "STEEL_SCRAP": "120101", "ALUMINIUM_SCRAP": "120103",
    "WOOD_OFFCUTS": "030105", "WOOD_CHIPS": "030105", "CARDBOARD": "150101", "USED_OIL": "200125",
    "SOLVENT_WASTE": "140603", "CONCRETE_RUBBLE": "170101", "GLASS_CULLET": "191205",
}


class Precedent(models.Model):
    _name = "ecosymbio.precedent"
    _description = "Documented industrial symbiosis exchange (MAESTRI library)"
    _order = "case_ref, exchange_ref"

    exchange_ref = fields.Char(string="Exchange", required=True, index=True)
    case_ref = fields.Char(string="Case", required=True, index=True)
    case_label = fields.Char(string="Case reference")
    country = fields.Char()
    waste = fields.Char(string="Waste description")
    ewc = fields.Char(string="EWC code(s)", help="One or several 6-digit codes separated by '/'.")
    donor_nace = fields.Char(string="Donor NACE")
    receiver_nace = fields.Char(string="Receiver NACE")
    hazardous = fields.Boolean()
    final_use = fields.Char()
    status = fields.Char()
    source = fields.Char(default="MAESTRI (Evans et al., 2017), CC BY-SA 4.0", readonly=True)

    _sql_constraints = [("exchange_ref_uniq", "unique(exchange_ref)", "This exchange is already recorded.")]

    @api.model
    def _corpus(self):
        """Echanges exploitables par le moteur (les trois codes connus), sous forme de dicts purs."""
        out = []
        for rec in self.sudo().search([]):
            if not (rec.ewc and rec.donor_nace and rec.receiver_nace):
                continue
            out.append({
                "ref": rec.exchange_ref, "case": rec.case_ref, "label": rec.case_label or "cas %s" % rec.case_ref,
                "country": rec.country or "", "ewc": tuple(c for c in rec.ewc.split("/") if c),
                "donor": rec.donor_nace, "receiver": rec.receiver_nace, "waste": rec.waste or "",
            })
        return out

    @api.model
    def _post_update(self):
        """Appelee a chaque installation ou mise a jour : charge les precedents et renseigne les codes EWC vides."""
        self._load_csv()
        materials = self.env["ecosymbio.material"].with_context(active_test=False)
        for code, ewc in MATERIAL_EWC.items():
            materials.search([("code", "=", code), ("ewc_code", "=", False)]).write({"ewc_code": ewc})

    @api.model
    def _load_csv(self):
        existing = {r.exchange_ref: r for r in self.sudo().search([])}
        created = 0
        with file_open(DATA_FILE, "rb") as raw:   # octets + decodage explicite : independant de la locale (Windows)
            for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", newline="")):
                vals = {
                    "exchange_ref": row["exchange_ref"], "case_ref": row["case_ref"], "case_label": row["case_label"],
                    "country": row["country"], "waste": row["waste"], "ewc": row["ewc"],
                    "donor_nace": row["donor_nace"], "receiver_nace": row["receiver_nace"],
                    "hazardous": row["hazardous"] == "1", "final_use": row["final_use"], "status": row["status"],
                }
                rec = existing.get(vals["exchange_ref"])
                if rec:
                    rec.write(vals)
                else:
                    self.sudo().create(vals)
                    created += 1
        return created

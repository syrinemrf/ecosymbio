"""Sixieme critere (precedents reels) : rebase les poids par defaut sans toucher a une configuration modifiee."""
import unicodedata

from lxml import etree

from odoo import SUPERUSER_ID, api
from odoo.tools import file_open

OLD = {"w_material": 0.35, "w_quantity": 0.25, "w_distance": 0.15, "w_date": 0.10, "w_eco": 0.15}
NEW = {"w_material": 0.315, "w_quantity": 0.225, "w_distance": 0.135, "w_date": 0.09, "w_eco": 0.135,
       "w_precedent": 0.10}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for config in env["ecosymbio.engine.config"].with_context(active_test=False).search([]):
        if all(abs(config[k] - v) < 1e-9 for k, v in OLD.items()):
            config.write(NEW)
    _restore_accents(env)


def _fold(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()


def _restore_accents(env):
    """Les donnees de reference sont en noupdate : on y reporte les libelles accentues, sans ecraser
    une valeur modifiee par l'utilisateur (seules les valeurs egales a l'ancienne version sans accents changent)."""
    for filename in ("data/reference_data.xml", "data/emission_factors.xml"):
        with file_open("ecosymbio_ai/" + filename, "rb") as fh:
            root = etree.parse(fh).getroot()
        for rec in root.iter("record"):
            record = env.ref("ecosymbio_ai." + rec.get("id"), raise_if_not_found=False)
            if not record or record._name != rec.get("model"):
                continue
            for field in rec.findall("field"):
                name, new = field.get("name"), field.text
                if name in ("name", "description", "note", "source") and new and name in record._fields:
                    if record[name] != new and record[name] == _fold(new):
                        record.write({name: new})

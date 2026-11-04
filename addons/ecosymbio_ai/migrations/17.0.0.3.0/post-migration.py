"""Supprime les facteurs d'emission retires de la source (valeurs indicatives de la premiere version)."""
from odoo import SUPERUSER_ID, api

OBSOLETE = ("f_virgin_textile", "f_prep_textile", "f_virgin_feed", "f_prep_organic")


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for name in OBSOLETE:
        record = env.ref("ecosymbio_ai." + name, raise_if_not_found=False)
        if record:
            record.unlink()

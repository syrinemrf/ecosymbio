"""Sixieme critere (precedents reels) : rebase les poids par defaut sans toucher a une configuration modifiee."""
from odoo import SUPERUSER_ID, api

OLD = {"w_material": 0.35, "w_quantity": 0.25, "w_distance": 0.15, "w_date": 0.10, "w_eco": 0.15}
NEW = {"w_material": 0.315, "w_quantity": 0.225, "w_distance": 0.135, "w_date": 0.09, "w_eco": 0.135,
       "w_precedent": 0.10}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for config in env["ecosymbio.engine.config"].with_context(active_test=False).search([]):
        if all(abs(config[k] - v) < 1e-9 for k, v in OLD.items()):
            config.write(NEW)

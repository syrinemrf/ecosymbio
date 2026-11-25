from odoo import _, fields, models

SECTORS = [
    ("textile", "Textile et habillement"),
    ("agrifood", "Agroalimentaire"),
    ("construction", "Construction et matériaux"),
    ("chemicals", "Chimie et plastiques"),
    ("metal", "Métallurgie et mécanique"),
    ("wood_paper", "Bois, papier et carton"),
    ("energy", "Énergie et eau"),
    ("services", "Services et commerce"),
    ("other", "Autre"),
]


class ResPartner(models.Model):
    _inherit = "res.partner"

    ecosymbio_member = fields.Boolean(string="EcoSymbio member", tracking=True, copy=False)
    ecosymbio_verified = fields.Boolean(string="Verified company", tracking=True, copy=False)
    ecosymbio_notify = fields.Boolean(
        string="E-mail notifications", default=True,
        help="Send e-mails to this company for new opportunities, answers and agreements.")
    ecosymbio_sector = fields.Selection(SECTORS, string="Sector (broad)")
    ecosymbio_activity = fields.Char(string="Precise activity")
    ecosymbio_nace_code = fields.Char(string="NACE code")
    ecosymbio_governorate = fields.Char(string="Governorate")
    ecosymbio_latitude = fields.Float(string="Latitude", digits=(10, 7))
    ecosymbio_longitude = fields.Float(string="Longitude", digits=(10, 7))

    def action_ecosymbio_send_test_mail(self):
        """Envoie un e-mail de test a l'utilisateur courant et affiche le resultat reel du serveur sortant."""
        self.ensure_one()
        ok, detail = self.env["ecosymbio.notification"].send_test(self.env.user.email)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("E-mail de test"), "message": detail, "sticky": not ok,
                       "type": "success" if ok else "danger"},
        }

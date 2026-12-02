"""Notifications e-mail aux entreprises.

Regle de confidentialite : un e-mail ne revele JAMAIS plus que ce que le portail montrerait au meme moment.
Avant l'accord des deux parties, il ne contient ni nom ni coordonnees de la contrepartie, seulement le secteur
ou le profil autorise par le niveau de divulgation (`counterpart_label`).
Les e-mails sont mis en file d'attente (`mail.mail`) puis envoyes par la tache planifiee d'Odoo. Cette tache ne
tourne qu'une fois par heure par defaut : on la declenche (`_trigger`) apres chaque mise en file pour que
l'envoi parte dans la minute qui suit, sans attendre.
"""
import logging
from html import escape

from odoo import _, api, models

_logger = logging.getLogger(__name__)


class Notification(models.AbstractModel):
    _name = "ecosymbio.notification"
    _description = "EcoSymbio e-mail notifications"

    # ----------------------------------------------------------------- bas niveau

    @api.model
    def _recipients(self, partner):
        """Adresses de l'entreprise : son e-mail et ceux de ses contacts, si elle accepte les notifications."""
        partner = partner.sudo()
        if not partner.ecosymbio_notify:
            return []
        emails = []
        for p in partner | partner.child_ids.filtered(lambda c: c.type == "contact" and c.active):
            if p.email and p.email not in emails:
                emails.append(p.email)
        return emails

    @api.model
    def _base_url(self):
        return (self.env["ir.config_parameter"].sudo().get_param("web.base.url") or "").rstrip("/")

    @api.model
    def _send(self, partner, subject, lines, link=None, link_label=None):
        emails = [] if self.env.context.get("ecosymbio_no_mail") else self._recipients(partner)
        if not emails:
            return self.env["mail.mail"]
        body = "".join("<p>%s</p>" % line for line in lines)
        if link:
            body += '<p><a href="%s" style="background:#2e7d4f;color:#fff;padding:8px 14px;border-radius:4px;' \
                    'text-decoration:none;">%s</a></p>' % (escape(link), escape(link_label or _("Ouvrir")))
        body += '<p style="color:#888;font-size:12px;">%s</p>' % escape(
            _("Notification EcoSymbio. Vous pouvez désactiver ces e-mails sur la fiche de votre entreprise."))
        mail = self.env["mail.mail"].sudo().create({
            "subject": "[EcoSymbio] %s" % subject,
            "body_html": body,
            "email_to": ", ".join(emails),
            "auto_delete": True,
        })
        self._wake_queue()
        return mail

    @api.model
    def _wake_queue(self):
        """Demande a la tache d'envoi de passer des que possible (sinon : jusqu'a une heure d'attente)."""
        cron = self.env.ref("mail.ir_cron_mail_scheduler_action", raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()

    @api.model
    def send_test(self, recipient):
        """E-mail de test envoye IMMEDIATEMENT a `recipient` ; retourne (ok, detail) d'apres l'etat reel du mail.

        Sert a verifier la configuration SMTP depuis l'interface : le resultat est celui du serveur sortant,
        pas une simple mise en file.
        """
        recipient = (recipient or "").strip()
        if not recipient:
            return False, _("Aucune adresse e-mail pour le destinataire.")
        mail = self.env["mail.mail"].sudo().create({
            "subject": "[EcoSymbio] %s" % _("Test d'envoi"),
            "body_html": "<p>%s</p>" % escape(_("Ceci est un e-mail de test de la plateforme EcoSymbio AI. "
                                                  "Si vous le lisez, l'envoi fonctionne.")),
            "email_to": recipient,
            "auto_delete": False,
        })
        mail.send(raise_exception=False)
        mail.invalidate_recordset()
        if mail.state == "sent":
            return True, _("E-mail de test envoyé à %s.", recipient)
        return False, _("Échec de l'envoi : %s", mail.failure_reason or mail.state)

    @api.model
    def _opportunity_link(self, match):
        return "%s/my/ecosymbio/opportunity/%d" % (self._base_url(), match.id)

    # ----------------------------------------------------------------- evenements

    @api.model
    def match_created(self, match):
        match = match.sudo()
        for side, partner in (("supplier", match.supplier_id), ("receiver", match.receiver_id)):
            verb = _("offrir") if side == "supplier" else _("recevoir")
            self._send(
                partner,
                _("Nouvelle opportunité : %(material)s", material=match.material_id.name),
                [escape(_(
                    "Le moteur a trouvé un partenaire possible pour %(verb)s %(qty).0f kg de %(material)s "
                    "(score %(score).2f, distance : %(band)s).",
                    verb=verb, qty=match.quantity_kg, material=match.material_id.name,
                    score=match.final_score, band=match.distance_band)),
                 escape(_("Son identité n'est pas révélée avant l'accord des deux parties."))],
                self._opportunity_link(match), _("Voir l'opportunité"))

    @api.model
    def party_answered(self, match, side, decision):
        """Informe l'AUTRE partie, sans nom tant que l'accord n'est pas conclu."""
        match = match.sudo()
        other_partner = match.receiver_id if side == "supplier" else match.supplier_id
        if match.state == "agreed":
            return  # l'e-mail d'accord (plus riche) est envoye par `agreement_reached`
        texts = {
            "interested": _("La contrepartie a exprimé son intérêt pour l'opportunité %(name)s."),
            "accepted": _("La contrepartie a accepté l'opportunité %(name)s. Votre réponse conclut l'accord."),
            "refused": _("La contrepartie a décliné l'opportunité %(name)s : elle est clôturée."),
        }
        if decision not in texts:
            return
        self._send(other_partner, _("Réponse de la contrepartie : %(name)s", name=match.name),
                   [escape(texts[decision] % {"name": match.name})],
                   self._opportunity_link(match), _("Voir l'opportunité"))

    @api.model
    def agreement_reached(self, match):
        """Accord des deux parties : l'identite est alors revelee dans la limite du niveau maximal accepte."""
        match = match.sudo()
        level = int(match.disclosure_level or 0)
        for partner, other in ((match.supplier_id, match.receiver_id), (match.receiver_id, match.supplier_id)):
            lines = [escape(_("Les deux parties ont accepté l'opportunité %(name)s : un échange est prévu.",
                              name=match.name))]
            if level >= 2:
                contact = " - ".join(filter(None, [other.email, other.phone])) or _("(voir le portail)")
                lines.append(escape(_("Contrepartie : %(name)s, %(contact)s.", name=other.name, contact=contact)))
            else:
                lines.append(escape(_("Les coordonnées sont limitées par le niveau de divulgation choisi.")))
            lines.append(escape(_("Confirmez l'échange sur le portail dès qu'il a eu lieu.")))
            self._send(partner, _("Accord conclu : %(name)s", name=match.name), lines,
                       self._opportunity_link(match), _("Voir l'opportunité"))

    @api.model
    def exchange_completed(self, transaction):
        trx = transaction.sudo()
        for partner in (trx.supplier_id, trx.receiver_id):
            self._send(partner, _("Échange réalisé : %(name)s", name=trx.name),
                       [escape(_("L'échange %(name)s est confirmé par les deux parties : %(qty).0f kg de %(mat)s.",
                                 name=trx.name, qty=trx.quantity_kg, mat=trx.material_id.name)),
                        escape(_("Impact estimé évité : %(co2).0f kg CO2e "
                                 "(estimation, voir la fourchette sur le portail).",
                                 co2=trx.co2_typical))],
                       "%s/my/ecosymbio/exchanges" % self._base_url(), _("Voir mes échanges"))

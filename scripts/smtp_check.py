"""Verification de bout en bout de l'envoi des notifications, avec un serveur SMTP local de capture.

Ce script ne remplace PAS un test avec le vrai serveur SMTP de l'entreprise : il prouve que la chaine complete
fonctionne (evenement metier -> mail.mail -> ir.mail_server -> protocole SMTP) et que le contenu respecte la regle de
confidentialite, sans rien envoyer a l'exterieur (le serveur de capture ecoute sur 127.0.0.1 uniquement).

Usage (depuis la racine du depot, base avec ecosymbio_ai installe) :
    python odoo-bin shell -d <base> --addons-path=... < scripts/smtp_check.py
Toutes les donnees creees sont annulees a la fin (rollback). Code de sortie non nul si une verification echoue.
"""
import socketserver
import threading
from datetime import timedelta

from odoo import fields

PORT = 2525
RECEIVED = []   # messages bruts recus par le serveur de capture


class _Handler(socketserver.StreamRequestHandler):
    """Serveur SMTP minimal : accepte tout, ne relaie rien, memorise le message."""

    def _say(self, text):
        self.wfile.write((text + "\r\n").encode())

    def handle(self):
        self._say("220 capture ESMTP")
        rcpt, data = [], None
        while True:
            line = self.rfile.readline()
            if not line:
                return
            cmd = line.decode("utf8", "replace").strip()
            up = cmd.upper()
            if up.startswith(("EHLO", "HELO")):
                self._say("250 capture")
            elif up.startswith("MAIL FROM"):
                rcpt = []
                self._say("250 ok")
            elif up.startswith("RCPT TO"):
                rcpt.append(cmd[8:].strip("<> :"))
                self._say("250 ok")
            elif up == "DATA":
                self._say("354 end with <CRLF>.<CRLF>")
                chunks = []
                while True:
                    row = self.rfile.readline()
                    if row in (b".\r\n", b".\n", b""):
                        break
                    chunks.append(row)
                data = b"".join(chunks).decode("utf8", "replace")
                RECEIVED.append({"to": list(rcpt), "raw": data})
                self._say("250 queued")
            elif up == "QUIT":
                self._say("221 bye")
                return
            else:
                self._say("250 ok")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _decoded(raw):
    """Texte lisible du message (corps decode, quoted-printable ou base64 compris)."""
    import email
    from email import policy
    msg = email.message_from_string(raw, policy=policy.default)
    body = msg.get_body(preferencelist=("html", "plain"))
    return (msg["Subject"] or "") + "\n" + (body.get_content() if body else "")


def _check(label, condition, failures):
    print("[%s] %s" % ("OK" if condition else "ECHEC", label))
    if not condition:
        failures.append(label)


def run(env):
    failures = []
    server = _Server(("127.0.0.1", PORT), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = env(context=dict(env.context, ecosymbio_no_auto_run=True, tracking_disable=True))
        env["ir.mail_server"].search([]).write({"active": False})
        env["ir.mail_server"].create({
            "name": "Capture locale (smtp_check)", "smtp_host": "127.0.0.1", "smtp_port": PORT,
            "smtp_encryption": "none", "from_filter": False, "sequence": 1})
        env["ir.config_parameter"].sudo().set_param("mail.catchall.domain", "capture.test")
        env["ir.config_parameter"].sudo().set_param("mail.default.from", "notifications@capture.test")
        env["mail.mail"].sudo().search([("state", "=", "outgoing")]).unlink()

        P = env["res.partner"]
        base = {"is_company": True, "ecosymbio_member": True, "ecosymbio_governorate": "Monastir"}
        a = P.create(dict(base, name="Alpha Textile Check", email="alpha@capture.test", ecosymbio_sector="textile",
                          ecosymbio_latitude=35.76, ecosymbio_longitude=10.81))
        b = P.create(dict(base, name="Beta Isolation Check", email="beta@capture.test",
                          ecosymbio_sector="construction", ecosymbio_latitude=35.82, ecosymbio_longitude=10.63))
        today = fields.Date.context_today(P)
        env["ecosymbio.surplus"].create({
            "partner_id": a.id, "material_id": env.ref("ecosymbio_ai.mat_cotton_scrap").id, "quantity": 500,
            "date_from": today, "date_to": today + timedelta(days=90), "state": "active"})
        env["ecosymbio.need"].create({
            "partner_id": b.id, "material_id": env.ref("ecosymbio_ai.mat_recycled_fibre").id, "quantity": 400,
            "date_from": today + timedelta(days=7), "date_to": today + timedelta(days=60),
            "max_distance_km": 150, "state": "active"})
        env["ecosymbio.match.run"]._run_engine(trigger="manual")
        match = env["ecosymbio.match"].search([("supplier_id", "=", a.id), ("receiver_id", "=", b.id)])
        _check("le moteur a propose une opportunite", len(match) == 1, failures)
        if not match:
            return failures

        def flush():
            before = len(RECEIVED)
            env["mail.mail"].sudo().process_email_queue()
            return RECEIVED[before:]

        new = flush()
        _check("2 e-mails 'nouvelle opportunité' reçus par le serveur SMTP", len(new) == 2, failures)
        text = " ".join(_decoded(m["raw"]) for m in new)
        _check("aucun nom de contrepartie avant l'accord", "Beta Isolation" not in text and "Alpha Textile" not in text,
               failures)

        match.sudo()._set_party_state("supplier", "accepted")
        step = flush()
        _check("une seule réponse transmise, à l'autre partie",
               len(step) == 1 and step[0]["to"] == ["beta@capture.test"], failures)
        _check("la réponse est anonyme", "Alpha Textile" not in _decoded(step[0]["raw"]) if step else False, failures)

        match.sudo()._set_party_state("receiver", "accepted")
        agreed = flush()
        _check("2 e-mails d'accord", len(agreed) == 2, failures)
        level = int(match.disclosure_level or 0)
        joined = " ".join(_decoded(m["raw"]) for m in agreed)
        _check("identité révélée uniquement si le niveau de divulgation = 2 (niveau actuel : %d)" % level,
               ("Beta Isolation" in joined) == (level >= 2), failures)

        a.ecosymbio_notify = False
        match.invalidate_recordset()
        env["ecosymbio.notification"].sudo().match_created(match)
        _check("une entreprise qui a désactivé les notifications ne reçoit rien",
               all(m["to"] != ["alpha@capture.test"] for m in flush()), failures)

        sent = env["mail.mail"].sudo().search([("email_to", "in", ["alpha@capture.test", "beta@capture.test"])])
        _check("aucun mail resté en erreur dans la file", not sent.filtered(lambda m: m.state == "exception"), failures)
    finally:
        server.shutdown()
        server.server_close()
        env.cr.rollback()
    return failures


_failures = run(env)  # noqa: F821 - `env` est fourni par `odoo-bin shell`
print("\nRésultat : %s" % ("TOUT EST OK" if not _failures else "%d vérification(s) en échec" % len(_failures)))
raise SystemExit(1 if _failures else 0)

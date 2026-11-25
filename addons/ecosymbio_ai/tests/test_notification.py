"""Notifications e-mail : contenu utile, mais jamais d'identite avant l'accord."""
from .common import EcoCase


class TestNotifications(EcoCase):
    def setUp(self):
        super().setUp()
        self.a.write({"email": "contact@a.test"})
        self.b.write({"email": "contact@b.test"})
        self.Mail = self.env["mail.mail"].sudo()
        self.Mail.search([]).unlink()

    def _mails(self, to=None):
        domain = [("email_to", "=", to)] if to else []
        return self.Mail.search(domain)

    def _propose(self):
        self.surplus(), self.need()
        self.run_engine()
        return self.Match.search([])

    def test_both_companies_are_told_about_a_new_opportunity_without_identity(self):
        self._propose()
        for email, other in (("contact@a.test", self.b), ("contact@b.test", self.a)):
            mails = self._mails(email)
            self.assertEqual(len(mails), 1)
            self.assertNotIn(other.name, mails.body_html)
            self.assertIn("/my/ecosymbio/opportunity/", mails.body_html)

    def test_answer_is_forwarded_to_the_other_party_only_and_anonymously(self):
        match = self._propose()
        self.Mail.search([]).unlink()
        match.action_manager_set("supplier", "interested")
        mails = self._mails()
        self.assertEqual(mails.mapped("email_to"), [self.b.email] if match.receiver_id == self.b else [self.a.email])
        self.assertNotIn(match.supplier_id.name, mails.body_html)

    def test_identity_is_revealed_in_the_agreement_mail_only(self):
        match = self._propose()
        self.Mail.search([]).unlink()
        match.action_manager_set("supplier", "accepted")
        self.assertNotIn(match.supplier_id.name, "".join(self._mails().mapped("body_html")))
        self.Mail.search([]).unlink()
        match.action_manager_set("receiver", "accepted")
        agreement = self._mails()
        self.assertEqual(len(agreement), 2)
        to_supplier = agreement.filtered(lambda m: m.email_to == match.supplier_id.email)
        self.assertIn(match.receiver_id.name, to_supplier.body_html)

    def test_opt_out_company_receives_nothing(self):
        self.a.ecosymbio_notify = False
        self._propose()
        self.assertFalse(self._mails("contact@a.test"))
        self.assertTrue(self._mails("contact@b.test"))

    def test_company_without_email_is_skipped_silently(self):
        self.a.email = False
        self._propose()
        self.assertEqual(len(self._mails()), 1)

    def test_completion_mail_carries_the_estimate_label(self):
        match = self._propose()
        match.action_manager_set("supplier", "accepted")
        match.action_manager_set("receiver", "accepted")
        self.Mail.search([]).unlink()
        match.transaction_ids.action_done()
        mails = self._mails()
        self.assertEqual(len(mails), 2)
        self.assertIn("estimation", mails[0].body_html)

    def test_demo_context_sends_no_mail(self):
        self.surplus(), self.need()
        self.env["ecosymbio.match.run"].with_context(ecosymbio_no_mail=True).sudo()._run_engine(trigger="manual")
        self.assertFalse(self._mails())

    # ------------------------------------------------------------ file d'envoi et e-mail de test

    def test_queue_is_woken_after_queueing(self):
        cron = self.env.ref("mail.ir_cron_mail_scheduler_action")
        Trigger = self.env["ir.cron.trigger"].sudo()
        before = Trigger.search_count([("cron_id", "=", cron.id)])
        self._propose()
        self.assertGreater(Trigger.search_count([("cron_id", "=", cron.id)]), before)

    def test_queue_is_not_woken_when_nobody_is_notified(self):
        cron = self.env.ref("mail.ir_cron_mail_scheduler_action")
        Trigger = self.env["ir.cron.trigger"].sudo()
        self.a.ecosymbio_notify = self.b.ecosymbio_notify = False
        before = Trigger.search_count([("cron_id", "=", cron.id)])
        self._propose()
        self.assertEqual(Trigger.search_count([("cron_id", "=", cron.id)]), before)

    def test_send_test_reports_success(self):
        ok, detail = self.env["ecosymbio.notification"].send_test("me@test.eco")
        self.assertTrue(ok, detail)
        mail = self._mails("me@test.eco")
        self.assertEqual(mail.state, "sent")
        self.assertIn("[EcoSymbio]", mail.subject)

    def test_send_test_reports_a_server_failure(self):
        from unittest.mock import patch
        with patch("odoo.addons.base.models.ir_mail_server.IrMailServer.send_email",
                   side_effect=Exception("SMTP refuse")):
            ok, detail = self.env["ecosymbio.notification"].send_test("me@test.eco")
        self.assertFalse(ok)
        self.assertIn("SMTP refuse", detail)
        self.assertEqual(self._mails("me@test.eco").state, "exception")

    def test_send_test_without_address(self):
        ok, _detail = self.env["ecosymbio.notification"].send_test("")
        self.assertFalse(ok)

    def test_partner_button_returns_a_client_notification(self):
        self.env.user.email = "admin@test.eco"
        action = self.a.action_ecosymbio_send_test_mail()
        self.assertEqual(action["tag"], "display_notification")
        self.assertEqual(action["params"]["type"], "success")

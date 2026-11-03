from odoo.tests.common import TransactionCase


class TestResPartner(TransactionCase):
    def test_company_is_not_member_by_default(self):
        partner = self.env["res.partner"].create({"name": "TextilePro", "is_company": True})
        self.assertFalse(partner.ecosymbio_member)
        self.assertFalse(partner.ecosymbio_verified)

    def test_member_flag_is_stored(self):
        partner = self.env["res.partner"].create({"name": "GreenBuild", "is_company": True, "ecosymbio_member": True})
        self.assertTrue(partner.ecosymbio_member)
        self.assertIn(partner, self.env["res.partner"].search([("ecosymbio_member", "=", True)]))

    def test_groups_hierarchy(self):
        admin = self.env.ref("ecosymbio_ai.group_ecosymbio_admin")
        manager = self.env.ref("ecosymbio_ai.group_ecosymbio_manager")
        user = self.env.ref("ecosymbio_ai.group_ecosymbio_user")
        self.assertIn(manager, admin.trans_implied_ids)
        self.assertIn(user, manager.trans_implied_ids)

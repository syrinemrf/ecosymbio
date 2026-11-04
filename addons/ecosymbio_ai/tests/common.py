from datetime import timedelta

from odoo import fields
from odoo.tests.common import HttpCase, TransactionCase


class EcoMixin:
    """Entreprises fictives A (TextilePro), B (GreenBuild) et C (MetalSud) + utilitaires."""

    @classmethod
    def eco_setup(cls):
        cls.env = cls.env(context=dict(cls.env.context, ecosymbio_no_auto_run=True, tracking_disable=True))
        cls.today = fields.Date.context_today(cls.env["res.partner"])
        Partner = cls.env["res.partner"]
        common = {"is_company": True, "ecosymbio_member": True}
        cls.a = Partner.create(dict(common, name="TextilePro", ecosymbio_sector="textile",
                                    ecosymbio_activity="Confection", ecosymbio_governorate="Monastir",
                                    ecosymbio_latitude=35.7643, ecosymbio_longitude=10.8113))
        cls.b = Partner.create(dict(common, name="GreenBuild", ecosymbio_sector="construction",
                                    ecosymbio_activity="Isolants biosources", ecosymbio_governorate="Sousse",
                                    ecosymbio_verified=True,
                                    ecosymbio_latitude=35.8256, ecosymbio_longitude=10.6370))
        cls.c = Partner.create(dict(common, name="MetalSud", ecosymbio_sector="metal",
                                    ecosymbio_governorate="Gabes",
                                    ecosymbio_latitude=33.8815, ecosymbio_longitude=10.0982))
        ref = cls.env.ref
        cls.m_cotton = ref("ecosymbio_ai.mat_cotton_scrap")
        cls.m_fibre = ref("ecosymbio_ai.mat_recycled_fibre")
        cls.m_steel = ref("ecosymbio_ai.mat_steel_scrap")
        cls.m_solvent = ref("ecosymbio_ai.mat_solvent_waste")
        cls.Surplus = cls.env["ecosymbio.surplus"]
        cls.Need = cls.env["ecosymbio.need"]
        cls.Match = cls.env["ecosymbio.match"]
        cls.Run = cls.env["ecosymbio.match.run"]

    def d(self, days):
        return self.today + timedelta(days=days)

    def surplus(self, partner=None, material=None, qty=500, **kw):
        vals = dict(partner_id=(partner or self.a).id, material_id=(material or self.m_cotton).id, quantity=qty,
                    date_from=self.d(0), date_to=self.d(90), state="active")
        vals.update(kw)
        return self.Surplus.create(vals)

    def need(self, partner=None, material=None, qty=400, **kw):
        vals = dict(partner_id=(partner or self.b).id, material_id=(material or self.m_fibre).id, quantity=qty,
                    date_from=self.d(7), date_to=self.d(60), max_distance_km=150, state="active")
        vals.update(kw)
        return self.Need.create(vals)

    def run_engine(self):
        return self.Run._run_engine(trigger="test")

    @classmethod
    def portal_user(cls, company, login):
        contact = cls.env["res.partner"].create({"name": "Contact " + company.name, "parent_id": company.id})
        return cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Portal " + company.name, "login": login, "password": login, "partner_id": contact.id,
            "groups_id": [(6, 0, [cls.env.ref("base.group_portal").id])],
        })


class EcoCase(EcoMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.eco_setup()


class EcoHttpCase(EcoMixin, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.eco_setup()

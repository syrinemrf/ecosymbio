from odoo import http
from odoo.http import request

from odoo.addons.ecosymbio_ai.controllers.api import API, _json, api


class EcoSymbioQualifyApi(http.Controller):
    @http.route(f"{API}/materials/suggest", type="http", auth="none", methods=["GET"], csrf=False)
    @api
    def suggest_material(self, q="", **kw):
        """GET /materials/suggest?q=<description> : jusqu'a trois matieres proposees, avec leurs raisons."""
        return _json({"query": q[:500], "suggestions": request.env["ecosymbio.qualifier"].suggest(q)})

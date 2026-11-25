from odoo import http
from odoo.http import request
from werkzeug.exceptions import NotFound


class EcoSymbioQualify(http.Controller):
    @http.route("/my/ecosymbio/qualify", type="http", auth="user", methods=["POST"], website=True)
    def qualify(self, description="", **kw):
        """Suggestions de matieres pour la description saisie. Ne cree ni ne modifie rien."""
        user = request.env.user
        if user._is_internal() or not user.partner_id.commercial_partner_id.sudo().ecosymbio_member:
            raise NotFound()
        suggestions = request.env["ecosymbio.qualifier"].suggest(description)
        return request.make_json_response({"suggestions": suggestions})

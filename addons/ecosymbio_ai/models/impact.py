from odoo import models

from ..tools import scoring


class Impact(models.AbstractModel):
    """Calcul d'impact net en fourchette. Service interne, sans donnee propre."""

    _name = "ecosymbio.impact"
    _description = "Net CO2 impact estimator"

    def _find_factor(self, kind, material=None):
        """Facteur le plus specifique : matiere, puis categorie la plus profonde, puis rien."""
        Factor = self.env["ecosymbio.emission.factor"].sudo()
        if kind == "transport":
            return Factor.search([("kind", "=", "transport")], order="id", limit=1)
        if not material:
            return Factor
        found = Factor.search([("kind", "=", kind), ("material_id", "=", material.id)], order="id", limit=1)
        if found:
            return found
        ancestors = scoring.path_ids(material.category_id.parent_path)
        for cat_id in reversed(ancestors):  # de la categorie la plus profonde vers la racine
            found = Factor.search([("kind", "=", kind), ("category_id", "=", cat_id), ("material_id", "=", False)],
                                  order="id", limit=1)
            if found:
                return found
        return Factor

    def _estimate(self, supplier_material, need_material, qty_kg, distance_km):
        """Retourne un dict (low, typical, high, ...) ou None si la matiere vierge n'a pas de facteur.

        Hypotheses : la matiere vierge evitee est celle du besoin ; la preparation est celle de la
        matiere offerte. Prudent (low) : vierge bas, preparation et transport hauts ; optimiste
        (high) : l'inverse.
        """
        virgin = self._find_factor("virgin", need_material)
        if not virgin:
            return None
        prep = self._find_factor("preparation", supplier_material)
        transport = self._find_factor("transport")
        notes = []
        if not prep:
            notes.append("facteur de preparation absent, suppose nul")
        if not transport or distance_km is None:
            notes.append("transport non estime")
        d = distance_km or 0.0

        def pick(rec, level, default=0.0):
            return getattr(rec, level) if rec else default

        low = scoring.net_co2_kg(
            qty_kg, pick(virgin, "low"), pick(prep, "high"), d, pick(transport, "high") if transport else 0.0)
        typ = scoring.net_co2_kg(
            qty_kg, pick(virgin, "typical"), pick(prep, "typical"), d, pick(transport, "typical") if transport else 0.0)
        high = scoring.net_co2_kg(
            qty_kg, pick(virgin, "high"), pick(prep, "low"), d, pick(transport, "low") if transport else 0.0)
        factors = virgin | prep | transport
        for factor in factors.filtered("proxy"):
            notes.append("facteur de substitution utilise : %s" % factor.name)
        return {
            "low": low, "typical": typ, "high": high,
            "per_kg_typical": typ / qty_kg if qty_kg else 0.0,
            "virgin_typical": virgin.typical,
            "validated": all(factors.mapped("validated")),
            "factor_ids": factors.ids,
            "notes": notes,
        }

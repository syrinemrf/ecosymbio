"""Assistant de qualification des matieres.

A partir d'une description libre ("chutes de tissu en coton de notre atelier de confection"), propose jusqu'a trois
matieres du catalogue. Ce n'est PAS de l'apprentissage automatique :

1. Etape de base (toujours active) : similarite lexicale ponderee. Chaque mot de la description est pondere par sa
   rarete dans le catalogue (un mot present dans beaucoup de matieres, comme "chutes", compte peu). Le score est la
   moyenne harmonique de la couverture (part de la description reconnue) et de la precision (part du nom de la
   matiere retrouvee). Chaque suggestion indique les mots qui l'expliquent.
2. Verification optionnelle par un modele de langage (desactivee par defaut) : il ne peut que CHOISIR parmi les
   candidats de l'etape 1, jamais en inventer. Voir `_llm_check`.

Dans tous les cas, l'assistant ne cree ni ne modifie aucune annonce : il propose, l'entreprise choisit.
"""
import json
import logging
import math
import re
import unicodedata

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)

STOPWORDS = frozenset(
    "de des du la le les un une et ou en pour avec sans sur dans par au aux ce cet cette ces nos notre vos votre "
    "issu issus issue issues the and of for from with our qui que est sont a l d".split())
MIN_SCORE = 0.35
MAX_DESCRIPTION = 500
PARAM = "ecosymbio_ai_assistant."
DEFAULT_ENDPOINT = "https://api.anthropic.com/v1/messages"


def normalise(text):
    """Minuscules, sans accents, apostrophes et ponctuation remplacees par des espaces."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def stem(token):
    """Racinisation minimale (pluriels) pour que "chutes" et "chute" se rejoignent."""
    return token[:-1] if len(token) > 3 and token[-1] in "sx" else token


def tokens(text):
    return [stem(t) for t in normalise(text).split() if len(t) >= 3 and t not in STOPWORDS]


class Qualifier(models.AbstractModel):
    _name = "ecosymbio.qualifier"
    _description = "Material qualification assistant"

    # ------------------------------------------------------------ etape 1 : regles

    @api.model
    def _catalogue(self):
        """[(matiere, [(libelle, mots)])] : une entree par libelle (nom officiel en premier, puis synonymes)."""
        out = []
        for mat in self.env["ecosymbio.material"].search([]):
            names = [mat.name] + [s.strip() for s in (mat.synonyms or "").splitlines() if s.strip()]
            entries = [(n, tokens(n)) for n in names if tokens(n)]
            out.append((mat, entries))
        return out

    @api.model
    def _rules(self, text, limit):
        """Chaque libelle (nom ou synonyme) est note seul : sinon les synonymes d'une matiere diluent sa precision."""
        q_tokens = tokens(text)
        q_set = set(q_tokens)
        q_joined = " " + " ".join(q_tokens) + " "
        catalogue = self._catalogue()
        df = {}
        for _mat, entries in catalogue:
            for w in {w for _n, words in entries for w in words}:
                df[w] = df.get(w, 0) + 1
        n = max(len(catalogue), 1)
        weight = {w: math.log(1 + n / d) for w, d in df.items()}
        known = q_set & set(weight)              # mots de la description connus du catalogue
        if not known:
            return []
        total_known = sum(weight[w] for w in known)
        scored = []
        for mat, entries in catalogue:
            best = None
            for idx, (label, words) in enumerate(entries):
                common = known & set(words)
                if not common:
                    continue
                hit = sum(weight[w] for w in common)
                coverage = hit / total_known
                precision = hit / (sum(weight[w] for w in set(words)) or 1.0)
                score = 2 * coverage * precision / (coverage + precision)
                whole = " " + " ".join(words) + " " in q_joined       # le libelle entier figure dans le texte
                if whole:
                    score = max(score, 0.95 if idx == 0 else 0.9)
                if best is None or score > best[0]:
                    reasons = []
                    if whole:
                        reasons.append("le libellé « %s » figure dans la description" % label)
                    reasons.append("mots communs : %s" % ", ".join(sorted(common)))
                    best = (score, reasons)
            if best:
                scored.append((best[0], mat, best[1]))
        scored.sort(key=lambda s: (-s[0], s[1].name))
        return scored[:limit]

    @staticmethod
    def _confidence(score):
        return "élevée" if score >= 0.7 else "moyenne" if score >= 0.5 else "faible"

    @api.model
    def suggest(self, description, limit=3):
        """Retourne jusqu'a `limit` suggestions {id, name, category, hazardous, ewc_code, score, confidence,
        reasons, llm}. Liste vide si rien ne depasse le seuil."""
        text = (description or "").strip()[:MAX_DESCRIPTION]
        if len(tokens(text)) == 0:
            return []
        scored = self._rules(text, max(limit, 8))
        candidates = [(s, m, r) for s, m, r in scored if s >= MIN_SCORE]
        picked = self._llm_check(text, [m for _s, m, _r in scored]) if scored else None
        out = []
        for score, mat, reasons in candidates[:limit]:
            out.append({
                "id": mat.id, "name": mat.name, "category": mat.category_id.display_name,
                "hazardous": mat.hazardous, "ewc_code": mat.ewc_code or None,
                "score": round(score, 2), "confidence": self._confidence(score), "reasons": reasons,
                "llm": None,
            })
        if picked:
            for item in out:
                if item["id"] == picked["id"]:
                    item["llm"] = {"agrees": True, "reason": picked["reason"]}
                else:
                    item["llm"] = {"agrees": False}
        return out

    # ------------------------------------------------------------ etape 2 : modele de langage (optionnel)

    @api.model
    def _llm_check(self, text, materials):
        """Demande a un modele de langage de CHOISIR une matiere parmi les candidats. Desactive par defaut.

        Parametres systeme (reserves aux administrateurs) : ecosymbio_ai_assistant.llm_enabled ("1"),
        .llm_api_key, .llm_model, .llm_endpoint (par defaut l'API Messages d'Anthropic).
        Seul le texte tape par l'utilisateur est envoye (jamais le nom de l'entreprise). Toute erreur
        (reseau, delai, reponse invalide, identifiant hors candidats) est ignoree : on retombe sur les regles.
        """
        get = self.env["ir.config_parameter"].sudo().get_param
        if get(PARAM + "llm_enabled") != "1" or not materials:
            return None
        key, model = get(PARAM + "llm_api_key"), get(PARAM + "llm_model")
        if not key or not model:
            _logger.warning("Assistant de qualification : verification par modele activee mais cle ou modele absents.")
            return None
        listing = "\n".join("%d: %s (%s)" % (m.id, m.name, m.category_id.display_name) for m in materials)
        prompt = (
            "Choisis, parmi la liste numérotée ci-dessous, la matière qui correspond le mieux à la description. "
            "Réponds uniquement par un objet JSON {\"material_id\": <numéro>, \"reason\": \"<une phrase>\"} ; "
            "si aucune ne convient, réponds {\"material_id\": null, \"reason\": \"...\"}.\n\n"
            "Description : %s\n\nMatières :\n%s" % (text, listing))
        try:
            resp = requests.post(
                get(PARAM + "llm_endpoint") or DEFAULT_ENDPOINT,
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": model, "max_tokens": 200, "messages": [{"role": "user", "content": prompt}]},
                timeout=10)
            resp.raise_for_status()
            data = json.loads(resp.json()["content"][0]["text"])
            chosen = data.get("material_id")
            if chosen in {m.id for m in materials}:
                return {"id": chosen, "reason": str(data.get("reason") or "")[:300]}
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            _logger.warning("Assistant de qualification : verification par modele ignorée (%s).", exc)
        return None

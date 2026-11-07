"""Critere "Precedents reels" : raisonnement par cas sur des echanges de symbiose documentes.

Aucune dependance a Odoo. Idee : un surplus (code dechet EWC, secteur NACE du donneur) et un besoin (secteur NACE du
receveur) sont d'autant plus plausibles qu'un echange documente a mis en relation des dechets et des secteurs
proches. La proximite exploite la hierarchie des nomenclatures (comme Wu-Palmer pour les matieres) :

* EWC (chapitre 2 chiffres / sous-chapitre 4 / entree 6)      -> niveaux (2, 4, 6)
* NACE Rev.2 (division 2 chiffres / groupe 3 / classe 4)      -> niveaux (2, 3, 4)

Pour un echange documente k : w_k = sim_ewc * sim_receveur * (lambda + (1 - lambda) * sim_donneur).
Les echanges d'un meme cas ne sont pas independants : on garde le meilleur par cas, puis on combine les cas
par un OU bruite  S_p = 1 - prod(1 - w_cas).  Le score est donc dans [0, 1], et les preuves (cas, echanges)
qui le justifient sont retournees pour l'explication. Les constantes ne sont pas ajustees sur les donnees
d'evaluation (lambda = 0.5 fixe a priori ; sensibilite etudiee dans scripts/evaluate_precedents.py).
"""
import csv
from dataclasses import dataclass
from functools import lru_cache

EWC_LEVELS = (2, 4, 6)
NACE_LEVELS = (2, 3, 4)
DEFAULT_LAMBDA = 0.5


@dataclass(frozen=True)
class Config:
    lam: float = DEFAULT_LAMBDA   # poids plancher du secteur donneur
    use_ewc: bool = True
    use_receiver: bool = True
    use_donor: bool = True
    hier_ewc: bool = True         # False : egalite stricte des codes EWC (pas de lissage hierarchique)
    hier_nace: bool = True        # idem pour les codes NACE
    mode: str = "noisy_or"        # "noisy_or" (V1) ou "kernel" (V2 : masse de noyau + a priori de popularite)
    alpha: float = 1.0            # V2 : poids de l'a priori de popularite (en "cas fictifs")


@lru_cache(maxsize=None)
def code_sim(a, b, levels, hierarchy=True):
    """Fraction de niveaux de nomenclature partages (prefixe commun), 1.0 si les codes sont egaux."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if not hierarchy:
        return 0.0
    depth = 0
    for n in levels:
        if len(a) >= n and len(b) >= n and a[:n] == b[:n]:
            depth += 1
        else:
            break
    return depth / len(levels)


def ewc_sim(query, codes, hierarchy=True):
    """Plusieurs codes EWC peuvent decrire un meme echange : on retient le plus proche."""
    return max((code_sim(query, c, EWC_LEVELS, hierarchy) for c in codes), default=0.0)


def normalise_nace(value):
    """'14.13' -> '1413' ; vide si le code n'a pas 2 a 4 chiffres."""
    text = str(value or "").replace(".", "").strip()
    return text if text.isdigit() and 2 <= len(text) <= 4 else ""


def load_corpus(path):
    """Lit precedents.csv ; ne garde que les echanges dont les trois codes sont connus."""
    corpus = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            codes = tuple(c for c in row["ewc"].split("/") if c)
            if codes and row["donor_nace"] and row["receiver_nace"]:
                corpus.append({
                    "ref": row["exchange_ref"], "case": row["case_ref"], "label": row["case_label"],
                    "country": row["country"], "ewc": codes, "donor": row["donor_nace"],
                    "receiver": row["receiver_nace"], "waste": row["waste"],
                })
    return corpus


def _exchange_weights(corpus, ewc, donor, cfg):
    """Partie de w_k qui ne depend pas du receveur candidat : [(echange, base)]."""
    out = []
    for ex in corpus:
        base = ewc_sim(ewc, ex["ewc"], cfg.hier_ewc) if cfg.use_ewc else 1.0
        if base <= 0:
            continue
        if cfg.use_donor:
            base *= cfg.lam + (1 - cfg.lam) * code_sim(donor, ex["donor"], NACE_LEVELS, cfg.hier_nace)
        if base > 0:
            out.append((ex, base))
    return out


def _combine(weights_by_case):
    prod = 1.0
    for w in weights_by_case.values():
        prod *= 1.0 - w
    return 1.0 - prod


def _priors(corpus, exclude_case=None):
    """Part des cas documentes ayant eu ce secteur pour receveur (a priori de popularite, V2)."""
    seen = {(e["case"], e["receiver"]) for e in corpus if e["case"] != exclude_case}
    counts = {}
    for _case, recv in seen:
        counts[recv] = counts.get(recv, 0) + 1
    total = sum(counts.values()) or 1
    return {r: c / total for r, c in counts.items()}


def _case_weights(base, cand, cfg):
    best = {}
    for ex, b in base:
        w = b * (code_sim(cand, ex["receiver"], NACE_LEVELS, cfg.hier_nace) if cfg.use_receiver else 1.0)
        if w > best.get(ex["case"], (0.0,))[0]:
            best[ex["case"]] = (w, ex)
    return best


def _value(best, prior, cfg):
    weights = {c: w for c, (w, _) in best.items()}
    if cfg.mode == "kernel":
        return sum(weights.values()) + cfg.alpha * prior
    return _combine(weights)


def rank_receivers(corpus, ewc, donor, candidates, cfg=Config(), exclude_case=None):
    """Classe des secteurs receveurs candidats par valeur decroissante (ordre stable : code croissant)."""
    base = [(ex, b) for ex, b in _exchange_weights(corpus, ewc, donor, cfg) if ex["case"] != exclude_case]
    priors = _priors(corpus, exclude_case) if cfg.mode == "kernel" else {}
    scored = sorted((-_value(_case_weights(base, c, cfg), priors.get(c, 0.0), cfg), c) for c in candidates)
    return [(cand, -s) for s, cand in scored]


def score(corpus, ewc, donor, receiver, cfg=Config(), exclude_case=None, top=3):
    """Score S_p dans [0, 1] et preuves [(poids, echange)] des cas les plus proches.

    V1 : le OU bruite est deja dans [0, 1]. V2 : valeur du secteur receveur rapportee a la meilleure valeur parmi
    les secteurs receveurs connus ("100 % = la destination la plus documentee pour ce dechet").
    Sans aucune donnee pertinente : (0.0, []).
    """
    base = [(ex, b) for ex, b in _exchange_weights(corpus, ewc, donor, cfg) if ex["case"] != exclude_case]
    best = _case_weights(base, receiver, cfg)
    evidence = sorted(best.values(), key=lambda t: (-t[0], t[1]["ref"]))[:top]
    if cfg.mode != "kernel":
        return _combine({c: w for c, (w, _) in best.items()}), evidence
    priors = _priors(corpus, exclude_case)
    candidates = {ex["receiver"] for ex in corpus} | {receiver}
    values = {c: _value(_case_weights(base, c, cfg), priors.get(c, 0.0), cfg) for c in candidates}
    top_value = max(values.values()) or 1.0
    if not best:
        return 0.0, []
    return min(1.0, values[receiver] / top_value), evidence

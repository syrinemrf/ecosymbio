"""Fonctions de calcul pures du moteur EcoSymbio.

Aucune dependance a Odoo : chaque formule du cahier des charges (section 6)
peut ainsi etre verifiee a la main dans des tests unitaires.
"""
import math

EARTH_RADIUS_KM = 6371.0088

SCORE_KEYS = ("material", "quantity", "distance", "date", "eco", "precedent")


def clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def haversine_km(lat1, lon1, lat2, lon2):
    """Distance orthodromique en km entre deux points (degres decimaux)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def path_ids(parent_path):
    """Identifiants des ancetres d'une categorie, de la racine a elle-meme."""
    return [int(p) for p in (parent_path or "").split("/") if p]


def common_depth(path_a, path_b):
    """Profondeur du plus petit ancetre commun (racine = 1, 0 si aucun)."""
    depth = 0
    for a, b in zip(path_ids(path_a), path_ids(path_b)):
        if a != b:
            break
        depth += 1
    return depth


def wu_palmer(path_a, path_b, leaf_a=True, leaf_b=True):
    """Similarite de Wu-Palmer entre deux matieres rattachees a des categories.

    Une matiere est une feuille placee sous sa categorie (profondeur + 1) :
    deux matieres distinctes d'une meme categorie ne valent donc pas 1.
    """
    depth_a = len(path_ids(path_a)) + (1 if leaf_a else 0)
    depth_b = len(path_ids(path_b)) + (1 if leaf_b else 0)
    if not depth_a or not depth_b:
        return 0.0
    return clamp(2.0 * common_depth(path_a, path_b) / (depth_a + depth_b))


def quantity_score(surplus_kg, need_kg):
    """Part du besoin couverte : min(surplus, besoin) / besoin."""
    if need_kg <= 0:
        return 0.0
    return clamp(min(surplus_kg, need_kg) / need_kg)


def distance_score(distance_km, max_km):
    """max(0, 1 - d / d_max)."""
    if max_km <= 0:
        return 0.0
    return clamp(1.0 - distance_km / max_km)


def _days(start, end):
    return (end - start).days + 1


def date_overlap(s_from, s_to, n_from, n_to):
    """Jours communs (inclusifs) entre la fenetre de disponibilite et celle du besoin.

    Retourne None si l'une des deux extremites du recouvrement n'est pas bornee.
    """
    starts = [d for d in (s_from, n_from) if d]
    ends = [d for d in (s_to, n_to) if d]
    if not starts or not ends:
        return None
    return max(0, _days(max(starts), min(ends)))


def date_score(s_from, s_to, n_from, n_to):
    """Part de la fenetre de besoin couverte par la fenetre de disponibilite.

    Retourne None quand les dates ne permettent pas de conclure
    (le score est alors ignore dans la combinaison).
    """
    if not (n_from and n_to):
        return None
    need_days = _days(n_from, n_to)
    if need_days <= 0:
        return None
    overlap = date_overlap(s_from, s_to, n_from, n_to)
    if overlap is None:
        # surplus sans borne haute ou basse : on regarde seulement le cote borne
        if s_from and s_from > n_to:
            return 0.0
        if s_to and s_to < n_from:
            return 0.0
        return 1.0
    return clamp(overlap / need_days)


def combine(scores, weights):
    """Somme ponderee en ignorant les scores indisponibles (None).

    Les poids restants sont renormalises : un score absent ne penalise pas
    une paire, il ne la favorise pas non plus.
    Retourne (score_final, poids_utilises).
    """
    used = {k: w for k, w in weights.items() if scores.get(k) is not None and w > 0}
    total = sum(used.values())
    if total <= 0:
        return 0.0, {}
    final = sum(scores[k] * w for k, w in used.items()) / total
    return clamp(final), {k: w / total for k, w in used.items()}


def net_co2_kg(qty_kg, f_virgin, f_prep, distance_km, f_transport_tkm):
    """CO2e net evite (kg) : q (f_vierge - f_preparation) - (q/1000) d f_transport.

    f_virgin et f_prep en kg CO2e/kg, f_transport_tkm en kg CO2e/(t.km).
    """
    return qty_kg * (f_virgin - f_prep) - (qty_kg / 1000.0) * distance_km * f_transport_tkm


def distance_band(distance_km):
    """Tranche de distance exposee au niveau de divulgation 0."""
    if distance_km is None:
        return "distance inconnue"
    if distance_km < 25:
        return "moins de 25 km"
    if distance_km < 100:
        return "25 à 100 km"
    if distance_km < 300:
        return "100 à 300 km"
    return "plus de 300 km"



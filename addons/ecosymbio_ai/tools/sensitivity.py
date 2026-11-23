"""Analyse de sensibilite des poids (Python pur, sans Odoo).

Les poids du moteur sont des choix a priori (voir le cahier des charges) : on ne peut pas les presenter comme
"appris". On mesure donc a quel point les decisions en dependent. Principe : on perturbe chaque poids de maniere
independante par un facteur uniforme dans [1 - rel, 1 + rel] (les poids sont ensuite renormalises par `combine`),
et l'on regarde si la decision (score >= seuil) et le classement changent.
"""
import random

try:  # execution dans Odoo
    from .scoring import SCORE_KEYS, combine
except ImportError:  # execution en script autonome
    from scoring import SCORE_KEYS, combine


def perturbed_weights(weights, rel, rng):
    """Poids multiplies chacun par un facteur uniforme dans [1 - rel, 1 + rel]."""
    return {k: w * rng.uniform(1.0 - rel, 1.0 + rel) for k, w in weights.items()}


def pair_robustness(scores, weights, threshold, rel=0.30, n=300, seed=0):
    """Robustesse de la decision pour UNE paire.

    Retourne le score nominal, l'intervalle [min, max] observe sous perturbation, et la part des tirages ou la
    decision (score >= seuil) est identique a la decision nominale.
    """
    rng = random.Random(seed)
    nominal, _ = combine(scores, weights)
    accepted = nominal >= threshold
    values, same = [], 0
    for _ in range(n):
        value, _ = combine(scores, perturbed_weights(weights, rel, rng))
        values.append(value)
        same += (value >= threshold) == accepted
    return {
        "nominal": nominal, "accepted": accepted, "low": min(values), "high": max(values),
        "stable_share": same / n, "n": n, "rel": rel,
    }


def global_study(weights, threshold, rel=0.30, n_pairs=4000, n_draws=20, seed=2026, keys=SCORE_KEYS):
    """Etude globale, independante de toute donnee reelle : paires de scores tires uniformement dans [0, 1].

    Elle donne une borne theorique de la sensibilite du schema de poids, pas la sensibilite sur un corpus reel
    (qui n'existe pas encore). Retourne les statistiques agregees et l'effet un-poids-a-la-fois.
    """
    rng = random.Random(seed)
    pairs = [{k: rng.random() for k in keys} for _ in range(n_pairs)]
    nominal = [combine(p, weights)[0] for p in pairs]

    flips = abs_delta = 0.0
    order_flips = order_total = 0
    for _ in range(n_draws):
        w = perturbed_weights(weights, rel, rng)
        values = [combine(p, w)[0] for p in pairs]
        flips += sum((a >= threshold) != (b >= threshold) for a, b in zip(nominal, values))
        abs_delta += sum(abs(a - b) for a, b in zip(nominal, values))
        # ordre de paires de paires : le meilleur des deux reste-t-il le meilleur ?
        for i in range(0, n_pairs - 1, 2):
            if nominal[i] != nominal[i + 1]:
                order_total += 1
                order_flips += (nominal[i] > nominal[i + 1]) != (values[i] > values[i + 1])
    total = n_pairs * n_draws

    one_at_a_time = {}
    for k in weights:
        row = {}
        for label, factor in (("moins", 1.0 - rel), ("plus", 1.0 + rel)):
            w = dict(weights)
            w[k] = weights[k] * factor
            values = [combine(p, w)[0] for p in pairs]
            row[label] = {
                "decision_changes": sum(
                    (a >= threshold) != (b >= threshold) for a, b in zip(nominal, values)) / n_pairs,
                "mean_abs_delta": sum(abs(a - b) for a, b in zip(nominal, values)) / n_pairs,
            }
        one_at_a_time[k] = row
    return {
        "rel": rel, "n_pairs": n_pairs, "n_draws": n_draws, "seed": seed, "threshold": threshold,
        "decision_change_rate": flips / total,
        "mean_abs_score_change": abs_delta / total,
        "pair_order_flip_rate": order_flips / order_total if order_total else None,
        "one_at_a_time": one_at_a_time,
    }

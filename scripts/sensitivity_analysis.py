"""Analyse de sensibilite globale des poids du moteur : docs/evaluation/sensitivity.json et sensitivity.md.

Usage : python scripts/sensitivity_analysis.py [--rel 0.30] [--seed 2026]
Les poids et le seuil sont ceux par defaut du module (data/engine_config), lus dans le code, pas recopies.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addons" / "ecosymbio_ai" / "tools"))
import sensitivity as S  # noqa: E402

LABELS = {"material": "Matière", "quantity": "Quantité", "distance": "Distance", "date": "Dates",
          "eco": "Impact", "precedent": "Précédents"}


def defaults():
    src = (ROOT / "addons" / "ecosymbio_ai" / "models" / "engine_config.py").read_text(encoding="utf-8")

    def grab(name):
        return float(re.search(rf"{name}\s*=\s*fields\.Float\([^)]*?default=([0-9.]+)", src, re.S).group(1))

    weights = {"material": grab("w_material"), "quantity": grab("w_quantity"), "distance": grab("w_distance"),
               "date": grab("w_date"), "eco": grab("w_eco"), "precedent": grab("w_precedent")}
    return weights, grab("min_score")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rel", type=float, default=0.30)
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()
    weights, threshold = defaults()
    res = S.global_study(weights, threshold, rel=args.rel, seed=args.seed)
    res["weights"] = weights
    out = ROOT / "docs" / "evaluation"
    (out / "sensitivity.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [
        "# Analyse de sensibilité des poids",
        "",
        f"Perturbation : chaque poids multiplié par un facteur uniforme dans "
        f"[{1 - args.rel:.2f} ; {1 + args.rel:.2f}], "
        f"puis renormalisé. {res['n_pairs']} paires de scores tirées uniformément dans [0, 1] (aucune donnée réelle), "
        f"{res['n_draws']} tirages de poids, graine {args.seed}. Seuil de décision : {threshold:.2f}.",
        "",
        f"- Décisions (score ≥ seuil) qui changent : **{res['decision_change_rate'] * 100:.1f} %** des paires.",
        f"- Variation absolue moyenne du score : **{res['mean_abs_score_change']:.3f}** (échelle 0 à 1).",
        f"- Ordre de deux paires inversé : **{res['pair_order_flip_rate'] * 100:.1f} %** des comparaisons.",
        "",
        "## Un poids à la fois",
        "",
        f"| Critère | Poids | Décisions changées (−{args.rel:.0%}) | (+{args.rel:.0%}) | Δ moyen (−) | Δ moyen (+) |",
        "|---|---|---|---|---|---|",
    ]
    for k, w in weights.items():
        r = res["one_at_a_time"][k]
        lines.append(f"| {LABELS[k]} | {w:.3f} | {r['moins']['decision_changes'] * 100:.1f} % | "
                     f"{r['plus']['decision_changes'] * 100:.1f} % | {r['moins']['mean_abs_delta']:.3f} | "
                     f"{r['plus']['mean_abs_delta']:.3f} |")
    lines += ["", "## Lecture honnête", "",
              "Cette étude donne une borne théorique de la dépendance aux poids, sur des scores uniformes ; "
              "elle ne dit pas quels poids sont « les bons ». Sur un corpus réel, les mêmes outils "
              "(`tools/sensitivity.py`) s'appliquent aux scores observés. Chaque opportunité affiche sa propre "
              "robustesse (part des variations de poids qui laissent la décision inchangée)."]
    (out / "sensitivity.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

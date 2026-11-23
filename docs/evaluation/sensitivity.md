# Analyse de sensibilité des poids

Perturbation : chaque poids multiplié par un facteur uniforme dans [0.70 ; 1.30], puis renormalisé. 4000 paires de scores tirées uniformément dans [0, 1] (aucune donnée réelle), 20 tirages de poids, graine 2026. Seuil de décision : 0.30.

- Décisions (score ≥ seuil) qui changent : **1.3 %** des paires.
- Variation absolue moyenne du score : **0.014** (échelle 0 à 1).
- Ordre de deux paires inversé : **4.4 %** des comparaisons.

## Un poids à la fois

| Critère | Poids | Décisions changées (−30%) | (+30%) | Δ moyen (−) | Δ moyen (+) |
|---|---|---|---|---|---|
| Matière | 0.315 | 1.6 % | 1.5 % | 0.019 | 0.016 |
| Quantité | 0.225 | 1.4 % | 1.1 % | 0.015 | 0.014 |
| Distance | 0.135 | 1.0 % | 0.7 % | 0.010 | 0.009 |
| Dates | 0.090 | 0.7 % | 0.5 % | 0.007 | 0.006 |
| Impact | 0.135 | 1.0 % | 0.9 % | 0.010 | 0.009 |
| Précédents | 0.100 | 0.8 % | 0.7 % | 0.007 | 0.007 |

## Lecture honnête

Cette étude donne une borne théorique de la dépendance aux poids, sur des scores uniformes ; elle ne dit pas quels poids sont « les bons ». Sur un corpus réel, les mêmes outils (`tools/sensitivity.py`) s'appliquent aux scores observés. Chaque opportunité affiche sa propre robustesse (part des variations de poids qui laissent la décision inchangée).

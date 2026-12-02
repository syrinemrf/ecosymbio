# Résilience du réseau et aide à la décision (v0.8)

## Pourquoi

Une plateforme d'appariement crée des dépendances : quand un preneur n'a qu'un fournisseur, l'arrêt de ce
fournisseur interrompt son approvisionnement, et la matière du fournisseur repart en décharge si son seul preneur
disparaît. Deux travaux récents en tirent des leviers mesurables :

* **Xu, Liu, Nallapaneni, Fraccascia & Chopra (2026)**, *Resilience space of interdependent networks: insights from
  industrial symbiosis*, Reliability Engineering & System Safety 275, 112746. Sur 35 réseaux de symbiose, la
  connectivité, la dépendance et l'hétérogénéité de dépendance d'approvisionnement réduisent la résilience ; la
  **diversité des fournisseurs par flux**, les **stocks tampons** et l'**accès rapide à des fournisseurs de secours**
  l'augmentent.
* **Mollica, Nastasi & Fraccascia (2026)**, *The strategic role of waste inventories in industrial symbiosis*,
  Business Strategy and the Environment 35(4), 5236–5267 (DOI 10.1002/bse.70339). La rupture d'un lien bilatéral,
  souvent due à un déséquilibre offre/demande, menace le réseau ; des stocks de déchets renforcent chaque lien.

Les plateformes d'appariement étudiées (recommandation, graphes de connaissances, modèles de langage) cherchent de
*nouveaux* liens ; aucune, à notre connaissance, n'utilise ses propres données pour signaler la fragilité des liens
*existants*. C'est l'apport de cette version : rendre ces leviers **calculables par le facilitateur**.

## Définitions (code : `tools/resilience.py`, fonctions pures testées)

| Notion | Définition opérationnelle |
|---|---|
| Lien | Échange réalisé sur les 12 derniers mois ou prévu (accord des deux parties) ; masses cumulées |
| Flux d'approvisionnement | (preneur, matière reçue) ; ses fournisseurs actuels et leurs masses |
| Débouché | (fournisseur, matière offerte) ; ses preneurs actuels |
| Secours | Annonce **active** d'un autre membre, compatible au sens du moteur (même règle de matière, même distance maximale, pas de matière dangereuse) ; capacité = quantité encore disponible |
| Diversifié / secouru / fragile | ≥ 2 partenaires actuels / un seul mais au moins un secours / un seul sans secours |
| Couverture | Part de la masse des flux qui n'est pas fragile |
| Concentration | Indice de Herfindahl-Hirschman des parts des fournisseurs |
| Point de défaillance unique | Membre seul à assurer un flux fragile ; classé par CO₂e évité en jeu puis par masse |

**Simulation « et si ce membre partait ? »** : on retire le membre, on liste les flux perdus des deux côtés, puis on
affecte les secours aux flux les plus lourds d'abord, dans la limite de leurs quantités (un secours ne sert qu'une
fois par matière). Résultat : masse perdue, masse reprise, CO₂e évité menacé, membres touchés.

## Ce que voit qui

* **Gestionnaire** (tableau de bord de pilotage) : indice de couverture, flux à surveiller, points de défaillance,
  simulateur, et **actions recommandées** (relances, confirmations en retard, flux à sécuriser, opportunités qui
  diversifient, surplus qui expirent, besoins sans offre, échanges à bilan CO₂e négatif). Libellés anonymes
  (secteur, gouvernorat, numéro de site).
* **Entreprise** (portail et `GET /me/summary`, outil MCP `get_my_summary`) : l'état de *ses* flux, en nombres de
  partenaires et de secours, jamais leur identité ; un bandeau sur une opportunité qui lui apporterait un second
  fournisseur ; une comparaison anonyme (tiers d'activité, médiane) affichée seulement s'il y a au moins cinq membres
  actifs, pour qu'un agrégat ne désigne personne.

## Limites assumées

* Analyse du **premier ordre**, déterministe : pas de propagation en cascade, pas de délais, pas de stocks (la
  plateforme ne les connaît pas), contrairement aux simulations à événements discrets ou multi-agents des articles.
* Les fournisseurs actuels restants ne sont pas supposés pouvoir augmenter leurs volumes (marge inconnue).
* Un secours est une annonce publiée, pas un engagement ; la reprise calculée est un plafond.
* Les règles des actions recommandées sont des choix de conception (seuils de 14 et 30 jours) ; elles n'ont pas été
  validées avec des facilitateurs réels.
* Données de démonstration : 20 entreprises **fictives**, 12 mois d'historique généré par le vrai moteur ; seules les
  dates des échanges passés, et la date de création de deux opportunités (pour illustrer la relance), sont reculées.

# EcoSymbio AI

Plateforme de **symbiose industrielle** pour Odoo 17 (module `ecosymbio_ai`) : les entreprises publient leurs
surplus et leurs besoins en matières ; un moteur **explicable** propose des appariements et estime le CO₂ évité.
Projet de semestre (ITBS).

## Principes

* **Vrai module Odoo** : les entreprises sont des `res.partner`, les utilisateurs externes des utilisateurs *Portail*.
* **Pas de boîte noire** : score multicritère pondéré (matière, quantité, distance, date, impact, précédents réels), élimination
  tracée avec sa raison, explication affichée pour chaque proposition. Ce n'est pas du machine learning : le critère
  « précédents réels » est un raisonnement à partir de cas (similarité hiérarchique EWC et NACE avec 199 échanges réels
  de la base MAESTRI, CC BY-SA 4.0), évalué honnêtement dans `docs/evaluation/results.md` (parité avec les références
  de fréquence, pas de gain significatif).
* **Confidentialité progressive** : anonyme, puis profil après un intérêt, puis identité après acceptation des deux
  parties, plafonné par l'annonce.
* **CO₂ estimé, jamais « mesuré »** : facteurs UK DESNZ 2026, tracés feuille et cellule par `scripts/verify_factors.py`.

## Installation (Odoo 17 Community)

```bash
odoo-bin -c conf/odoo.conf -d ecosymbio_dev -i ecosymbio_ai     # première installation
odoo-bin -c conf/odoo.conf -d ecosymbio_dev -u ecosymbio_ai     # après une mise à jour du code
```

Puis, dans le menu EcoSymbio > Configuration, « Load demonstration dataset » (administrateur EcoSymbio). Les entreprises de
démonstration sont **fictives** et signalées comme telles. Ouvrir une session portail dans une fenêtre privée,
sur `…/web/login?db=ecosymbio_dev`.

## Tests

```bash
odoo-bin -c conf/odoo.conf -d <base_jetable> -i ecosymbio_ai --test-enable --test-tags /ecosymbio_ai --stop-after-init
ruff check addons scripts
```

149 tests Odoo (moteur, sécurité/règles d'accès, portail, import, API, précédents, tableau de bord, sensibilité, notifications, traduction) et 7 tests du
serveur MCP (`cd ecosymbio_mcp && pytest`).

Évaluation du critère « précédents réels » : `python scripts/evaluate_precedents.py` (voir `docs/evaluation/`).
Sensibilité des poids : `python scripts/sensitivity_analysis.py` (voir `docs/evaluation/sensitivity.md`).

## Pilotage, robustesse, notifications, langue

* **Tableau de bord de pilotage** (menu EcoSymbio > Steering dashboard, gestionnaires) : indicateurs réels, tendance
  mensuelle du CO₂e évité avec fourchette, offre et demande, entonnoir, flux entre secteurs, carte du réseau, transparence
  du moteur. Agrégats seulement ; l'impact *réalisé* est séparé du *prévu* ; un échange sans facteur d'émission est
  signalé, jamais compté comme zéro.
* **Robustesse aux poids** : chaque opportunité indique la part des variations de poids de ±30 % qui laissent la
  décision inchangée (`tools/sensitivity.py`). Les poids restent des choix a priori ; on mesure leur influence.
* **Notifications e-mail** (nouvelle opportunité, réponse de la contrepartie, accord, échange réalisé) : jamais plus
  d'identité que le portail n'en montrerait au même moment ; désactivables par entreprise.
* **Français** : `i18n/fr.po` traduit le back-office. Installer le français (Paramètres > Langues) rend aussi les
  pages Odoo du portail en français ; les comptes de démonstration l'utilisent alors automatiquement.

## Intégration

Import CSV depuis le portail et API JSON : voir [docs/API.md](docs/API.md). Serveur MCP pour un assistant (validation
humaine requise avant tout accord) : voir [ecosymbio_mcp/README.md](ecosymbio_mcp/README.md). L'API exige une seule base
de données (`dbfilter`), sinon elle répond 503. Conception (classes, cas d'utilisation,
architecture, séquences, états, moteur) : `docs/conception/`.

## Limites assumées

Proxy textile pour certains facteurs, pas de facteur de préparation, facteurs britanniques appliqués à la Tunisie,
fourchette large pour le PET, aucune mesure de charge, pas de limitation de débit sur l'API. Le corpus de précédents est
petit et européen, sans textile (le critère est alors ignoré et les poids renormalisés) ; les codes EWC ont été vérifiés
sur une transcription, EUR-Lex n'étant pas accessible. Sources et licences des données : `data/sources/SOURCES.md`.

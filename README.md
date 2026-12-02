<p align="center"><img src="docs/img/logo.png" alt="EcoSymbio AI" width="440"></p>

# EcoSymbio AI

Plateforme de **symbiose industrielle** pour Odoo 17 (module `ecosymbio_ai`) : les entreprises publient leurs
surplus et leurs besoins en matières ; un moteur **explicable** propose des appariements et estime le CO₂ évité.
Projet de semestre (ITBS).

## Principes

* **Vrai module Odoo** : les entreprises sont des `res.partner`, les utilisateurs externes des utilisateurs *Portail*.
* **Pas de boîte noire** : score multicritère pondéré (matière, quantité, distance, temps, économique), élimination
  tracée avec sa raison, explication affichée pour chaque proposition. Ce n'est pas du machine learning.
* **Confidentialité progressive** : anonyme, puis profil après un intérêt, puis identité après acceptation des deux
  parties, plafonné par l'annonce.
* **CO₂ estimé, jamais « mesuré »** : facteurs UK DESNZ 2026, tracés feuille et cellule par `scripts/verify_factors.py`.
* **Résilience du réseau (v0.8)** : la plateforme signale les flux qui dépendent d'un seul partenaire sans secours,
  les points de défaillance unique, simule le départ d'un membre et recommande des actions au facilitateur
  (voir [docs/RESILIENCE.md](docs/RESILIENCE.md), d'après Xu et al. 2026 et Mollica et al. 2026).

## Installation (Odoo 17 Community)

```bash
odoo-bin -c conf/odoo.conf -d ecosymbio_dev -i ecosymbio_ai     # première installation
odoo-bin -c conf/odoo.conf -d ecosymbio_dev -u ecosymbio_ai     # après une mise à jour du code
```

Puis, dans le menu EcoSymbio > Configuration, « Load demonstration dataset » (administrateur EcoSymbio) : 20 entreprises
**fictives** (coordonnées réelles des villes), 12 mois d'échanges générés par le vrai moteur, des opportunités ouvertes
et des situations à risque, pour que les tableaux de bord ne soient jamais vides. Comptes portail :
`<clé>@demo.ecosymbio` / `demo-<clé>` (par exemple `greenbuild@demo.ecosymbio` / `demo-greenbuild`). Ouvrir une session portail dans une fenêtre privée,
sur `…/web/login?db=ecosymbio_dev`.

## Tests

```bash
odoo-bin -c conf/odoo.conf -d <base_jetable> -i ecosymbio_ai --test-enable --test-tags /ecosymbio_ai --stop-after-init
ruff check addons scripts
```

213 tests : 174 pour le cœur (moteur, sécurité/règles d'accès, portail, import, API, notifications, résilience,
tableaux de bord, démonstration), 9 pour le stock, 8 pour le négoce, 22 pour l'assistant de qualification ; 8 tests
pour le serveur MCP. Vérification de l'envoi d'e-mails de bout en bout :
`scripts/smtp_check.py` (voir [docs/NOTIFICATIONS.md](docs/NOTIFICATIONS.md)).

## Modules optionnels

Le cœur (`ecosymbio_ai`) fonctionne seul. Trois extensions, indépendantes, s'installent à la demande :

| Module | Dépend de | Rôle |
|---|---|---|
| `ecosymbio_stock` | stock | détecte l'excédent de stock des produits surveillés et crée un **brouillon** d'annonce (jamais publiée automatiquement) |
| `ecosymbio_trade` | sale, purchase | à partir d'un échange, crée le devis de vente (fournisseur) ou la commande d'achat (receveur), si l'identité a été divulguée (niveau 2) |
| `ecosymbio_ai_assistant` | — | propose des matières à partir d'une description libre (règles pondérées expliquées ; vérification par modèle de langage facultative, désactivée par défaut) |

```bash
odoo-bin -c conf/odoo.conf -d ecosymbio_dev -i ecosymbio_stock,ecosymbio_trade,ecosymbio_ai_assistant
```

## Intégration

Import CSV depuis le portail et API JSON : voir [docs/API.md](docs/API.md). Conception (classes, cas d'utilisation,
architecture, séquences, états, moteur) : `docs/conception/`.

## Limites assumées

Proxy textile pour certains facteurs, pas de facteur de préparation, facteurs britanniques appliqués à la Tunisie,
fourchette large pour le PET, aucune mesure de charge, pas de limitation de débit sur l'API.

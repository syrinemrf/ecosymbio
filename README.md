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

106 tests (moteur, sécurité/règles d'accès, portail, import, API).

## Intégration

Import CSV depuis le portail et API JSON : voir [docs/API.md](docs/API.md). Conception (classes, cas d'utilisation,
architecture, séquences, états, moteur) : `docs/conception/`.

## Limites assumées

Proxy textile pour certains facteurs, pas de facteur de préparation, facteurs britanniques appliqués à la Tunisie,
fourchette large pour le PET, aucune mesure de charge, pas de limitation de débit sur l'API.

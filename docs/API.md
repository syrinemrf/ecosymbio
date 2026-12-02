# API JSON v1 — EcoSymbio

Pour brancher l'ERP ou un script d'une entreprise membre. Base : `/ecosymbio/api/v1`.

## Authentification

Clé d'API Odoo de l'utilisateur portail (*Mon compte > Sécurité > Nouvelle clé d'API*), envoyée en
`Authorization: Bearer <clé>`. Les droits sont ceux de l'utilisateur : l'entreprise est **toujours déduite de la clé**,
jamais d'un paramètre, et les niveaux de divulgation (anonyme, profil, identité) sont identiques à ceux du portail.
Les comptes internes ou non rattachés à une entreprise membre reçoivent `403`.

| Code | Sens |
|---|---|
| 200 | succès |
| 207 | import partiel : lire `results[i].errors` |
| 401 | clé absente, invalide ou expirée |
| 403 | compte non rattaché à une entreprise membre |
| 404 | objet inexistant **ou non visible** (même réponse, pour ne rien révéler) |
| 422 | données invalides |

## Routes

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/materials` | catalogue des matières (code, nom, catégorie, dangereuse) |
| GET | `/surplus`, `/need` | annonces de l'entreprise |
| POST | `/surplus`, `/need` (`?publish=1`) | crée ou met à jour une annonce ou une liste d'annonces |
| GET | `/opportunities` | opportunités visibles |
| GET | `/opportunities/<id>` | détail (score, explication, données selon le niveau de divulgation) |
| POST | `/opportunities/<id>/respond` | `{"decision": "interested" \| "accepted" \| "refused"}` |
| GET | `/exchanges` | échanges de l'entreprise (état, confirmations des deux parties) |
| GET | `/me/summary` | tableau de bord de l'entreprise : CO₂e évité sur 12 mois, opportunités en attente, sécurité de ses approvisionnements et débouchés (`secure`, `backed`, `fragile`, sans identité des partenaires), besoins sans offre, surplus qui expirent, position anonyme dans le réseau (si au moins 5 membres actifs) |
| POST | `/exchanges/<id>/confirm` | confirme, pour l'entreprise de la clé, que l'échange a eu lieu ; il est réalisé quand les deux ont confirmé |

Dans une opportunité, `score_detail` a des clés stables (`material`, `quantity`, `distance`, `date`, `eco`,
`precedent`) et `criteria_used` liste les critères réellement pris en compte : un critère absent de cette liste
n'a pas de donnée et n'entre pas dans le score (sa valeur dans `score_detail` n'a alors aucun sens).

## Importer des annonces

```bash
curl -X POST "$ODOO/ecosymbio/api/v1/surplus?publish=1" \
  -H "Authorization: Bearer $CLE" -H "Content-Type: application/json" \
  -d '[{"external_ref": "ERP-0042", "material": "COTTON_SCRAP", "quantity": 1.2, "unit": "t",
        "date_from": "2026-12-01", "recurrence": "monthly", "unit_price": 0.05}]'
```

* `external_ref` (clé de l'ERP) rend l'import **idempotent** : renvoyer la même ligne met à jour l'annonce au lieu
  de la dupliquer (unique par entreprise).
* Une ligne est validée en entier avant écriture ; les erreurs sont rendues ligne par ligne.
* Champs d'un surplus : `material`, `quantity`, `unit` (`kg`/`t`), `date_from`, `date_to`, `recurrence`,
  `min_lot_kg`, `unit_price`, `max_disclosure`, `note`. Champs d'un besoin : idem, plus `max_distance_km`,
  `max_price_per_kg`, `accept_hazardous` (sans `min_lot_kg` ni `unit_price`).
* Le même moteur sert à l'import CSV du portail (*Mes annonces > Importer un fichier CSV*), avec aperçu avant confirmation. Les
  en-têtes français ou anglais sont acceptés (`matiere`, `quantite`, `unite`, `date_debut`, `reference_externe`…).

## Limites connues

Pas de limitation de débit (rate limiting) ; taille maximale 1 Mo et 1000 lignes par import.

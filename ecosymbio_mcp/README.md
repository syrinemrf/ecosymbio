# ecosymbio-mcp

Serveur [MCP](https://modelcontextprotocol.io) pour EcoSymbio : un assistant (Claude, etc.) agit **pour une seule entreprise
membre** à travers l'API JSON v1 (voir `../docs/API.md`). C'est une couche mince : aucune règle métier ni accès direct à la base.
Tout ce qui est interdit à l'entreprise sur le portail l'est aussi ici, car l'API applique les mêmes règles d'accès.

## Outils

| Outil | Rôle | Engage l'entreprise |
|---|---|---|
| `list_materials` | catalogue des matières | non |
| `list_my_listings` | annonces (surplus ou besoins) | non |
| `publish_listing` | crée ou met à jour une annonce, la publie par défaut (idempotent via `external_ref`) | **oui** |
| `list_opportunities`, `get_opportunity` | opportunités, score par critère, explication, CO₂ évité estimé | non |
| `respond_to_opportunity` | `interested`, `accepted` ou `refused` | **oui** |
| `list_exchanges` | échanges planifiés ou réalisés | non |
| `get_my_summary` | tableau de bord de l'entreprise : impact sur 12 mois, sécurité de ses approvisionnements et débouchés, alertes | non |
| `confirm_exchange` | confirme qu'un échange a eu lieu | **oui** |

Les outils qui engagent l'entreprise ne sont pas déclarés en lecture seule (`readOnlyHint=false`) et leur description demande
à l'assistant l'accord explicite de l'utilisateur ; le client MCP doit aussi imposer sa propre confirmation.

## Installation

```bash
pip install ./ecosymbio_mcp          # Python >= 3.10, dépendance : mcp >= 1.12, < 2
```

1. Dans EcoSymbio (portail) : *Mon compte > Sécurité > Nouvelle clé d'API* (compte portail de l'entreprise).
2. Odoo doit n'exposer qu'une base (`dbfilter = ^ma_base$`) : l'API n'a pas de session pour choisir la base.
3. Déclarer le serveur chez le client MCP, par exemple pour Claude Desktop (`claude_desktop_config.json`) :

```json
{
  "mcpServers": {
    "ecosymbio": {
      "command": "ecosymbio-mcp",
      "env": {
        "ECOSYMBIO_URL": "https://ma-plateforme.example",
        "ECOSYMBIO_API_KEY": "<clé d'API>"
      }
    }
  }
}
```

`ECOSYMBIO_URL` doit être en https (http n'est accepté que pour localhost). La clé n'est lue que dans l'environnement, jamais
dans un paramètre d'outil, et n'apparaît dans aucun message d'erreur.

## Sécurité : ce que cela change et ce que cela ne change pas

* L'assistant a **les droits de l'entreprise**, pas plus : il ne voit pas l'identité de la contrepartie avant l'accord des deux parties.
* Une clé d'API donne accès à un compte : la révoquer dans Odoo suffit à couper l'assistant ; préférer un compte dédié.
* Le texte renvoyé par la plateforme (descriptions, explications) est une donnée, pas une instruction : un client MCP
  ne doit pas lui obéir.
* Pas de limitation de débit côté API pour l'instant.

## Tests

```bash
python -m unittest discover -s tests -v    # serveur HTTP factice : aucune instance Odoo nécessaire
```

La chaîne complète (assistant → MCP → Odoo) a été vérifiée sur une instance réelle : lecture des opportunités,
publication idempotente, réponse et révélation progressive du profil.

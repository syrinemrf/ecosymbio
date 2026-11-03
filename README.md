# EcoSymbio AI

Module **Odoo 17** de symbiose industrielle : des entreprises indépendantes déclarent leurs surplus et leurs besoins, un moteur de recommandation multicritère explicable propose des opportunités, les deux parties les acceptent, puis le module mesure l'impact estimé de l'échange.

Conception : [Cahier des charges et architecture](https://claude.ai/artifact/1xBVDZ2gbaxN58oPBoGYdU).

## Contenu du dépôt

| Chemin | Rôle |
| --- | --- |
| `addons/ecosymbio_ai/` | Le module Odoo (noyau du MVP) |
| `conf/odoo.conf.template` | Modèle de configuration ; `conf/odoo.conf` est généré et n'est pas versionné |
| `scripts/setup_dev.ps1` | Prépare l'environnement : venv, rôle PostgreSQL, configuration, premier test d'installation |
| `scripts/run_tests.ps1` | Lance les tests du module sur une base neuve |
| `.idea/` | Configurations de lancement PyCharm partagées |

## Environnement

- Odoo 17.0 Community installé avec l'installateur Windows (`C:\Program Files\Odoo 17.0.20260930`), utilisé en lecture seule : aucun code Odoo n'est copié dans le dépôt.
- Python 3.12, celui d'Odoo. Le dossier `.venv` en hérite les paquets (`--system-site-packages`) et ajoute les outils de développement.
- PostgreSQL 18 sur `localhost:5432`, avec un rôle dédié `ecosymbio`.
- Instance de développement sur le port **8070**, séparée du service Odoo (8069) et de ses bases.

## Première installation

Dans PowerShell, depuis la racine du dépôt :

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_dev.ps1
```

Le script demande une seule fois le mot de passe du super-utilisateur PostgreSQL (`postgres`), crée le rôle, génère `conf\odoo.conf`, crée la base `ecosymbio_dev` et installe le module. Il peut être relancé sans risque. Option `-SkipDb` si le rôle et la configuration existent déjà.

## PyCharm

1. `File > Open`, choisir la racine du dépôt.
2. `Settings > Project > Python Interpreter > Add Interpreter > Add Local Interpreter > Existing`, puis `.venv\Scripts\python.exe`.
3. Les configurations de lancement apparaissent en haut à droite :

| Configuration | Usage |
| --- | --- |
| Odoo - serveur (auto-reload) | Serveur de développement avec rechargement du code |
| Odoo - debug (sans reload) | À lancer avec le bouton Debug : le rechargement automatique casse le débogueur |
| Odoo - mettre à jour ecosymbio_ai | `-u ecosymbio_ai` après un changement de modèle ou de vue |
| Odoo - tests ecosymbio_ai | Tests du module sur la base `ecosymbio_test` |
| Odoo - shell | Shell Odoo sur `ecosymbio_dev` |

## Accès

`http://127.0.0.1:8070`, identifiants d'une base neuve : `admin` / `admin`.
Utiliser `127.0.0.1` et non `localhost` : le service Odoo du port 8069 partage sinon les cookies de `localhost` et les sessions s'écrasent.

## Tests et qualité

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_tests.ps1
.\.venv\Scripts\python.exe -m ruff check addons
```

## Notes

- Le projet est dans OneDrive : les secrets, les fichiers de données d'Odoo (`%LOCALAPPDATA%\EcoSymbio`) et les journaux ne sont pas versionnés. Pour un dépôt Git fiable, préférer un dossier hors OneDrive.
- Si l'installateur Odoo est mis à jour, le dossier change de nom : relancer `setup_dev.ps1 -OdooHome '<nouveau dossier>'` et mettre à jour le chemin dans `.idea/runConfigurations` et `.idea/ecosymbio.iml`.

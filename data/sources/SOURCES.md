# Sources de donnees

| Fichier | Source | Licence |
|---|---|---|
| `ghg-conversion-factors-2026-full-set.xlsx` | UK DESNZ / DEFRA, Greenhouse gas reporting: conversion factors 2026 | Open Government Licence v3.0 |
| `maestri_library.xlsx` | Evans, S., Benedetti, M., Holgado, M. (2017). Library of Industrial Symbiosis case studies and linked exchanges. Apollo, University of Cambridge. https://doi.org/10.17863/CAM.12608 | CC BY-SA 4.0 |

`addons/ecosymbio_ai/data/precedents.csv` est derive de `maestri_library.xlsx` par `scripts/build_precedents.py`
(lignes reprises sans modification, codes normalises) ; il reste donc sous CC BY-SA 4.0.

## Fond de carte

`addons/ecosymbio_ai/static/src/dashboard/tunisia_adm1.json` : frontières des 24 gouvernorats de Tunisie, dérivées de
geoBoundaries (gbOpen, TUN, ADM1, version simplifiée), elles-mêmes issues d'OpenStreetMap (année représentée : 2017).
Licence : Open Data Commons Open Database License 1.0 (ODbL), https://www.openstreetmap.org/copyright. Seule la précision
des coordonnées a été réduite (3 décimales). L'attribution figure sous la carte du tableau de bord.

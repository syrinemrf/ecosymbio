{
    "name": "EcoSymbio AI - Material qualification assistant",
    "summary": "Suggest the material of an announcement from a free-text description (explainable rules, "
               "optional language-model check, always validated by a human)",
    "version": "17.0.0.1.0",
    "category": "Sustainability",
    "author": "Syrine Maaref",
    "license": "LGPL-3",
    "depends": ["ecosymbio_ai"],
    "data": [
        "data/synonyms.xml",
        "views/material_views.xml",
        "views/portal_templates.xml",
    ],
    "assets": {
        "web.assets_frontend": ["ecosymbio_ai_assistant/static/src/js/qualify.js"],
    },
    "installable": True,
    "application": False,
}

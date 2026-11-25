{
    "name": "EcoSymbio AI - Stock bridge",
    "summary": "Detect surplus stock and prepare draft EcoSymbio surplus announcements (never auto-published)",
    "version": "17.0.0.1.0",
    "category": "Sustainability",
    "author": "Syrine Maaref",
    "license": "LGPL-3",
    "depends": ["ecosymbio_ai", "stock"],
    "data": [
        "views/product_views.xml",
        "views/menus.xml",
        "data/cron.xml",
    ],
    "installable": True,
    "application": False,
}

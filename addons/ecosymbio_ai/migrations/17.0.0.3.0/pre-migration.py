"""Les facteurs d'emission suivent desormais le fichier source a chaque mise a jour.

Dans les bases creees avant cette version, leurs identifiants externes portent le drapeau
« noupdate » : sans cette migration, Odoo ignorerait les nouvelles valeurs et garderait
d'anciens facteurs (par exemple les valeurs indicatives de la premiere version).
"""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE ir_model_data
           SET noupdate = FALSE
         WHERE module = 'ecosymbio_ai'
           AND model = 'ecosymbio.emission.factor'
        """
    )

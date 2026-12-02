# Rapport EcoSymbio AI (LaTeX)

Compilation (MiKTeX ou TeX Live) :

    xelatex rapport
    bibtex rapport
    xelatex rapport
    xelatex rapport

`pdflatex` fonctionne aussi. Les logos des technologies sont dans `figures/logos/` :
pour en ajouter un, déposez le fichier et appelez `\techlogo{nom.png}` dans le tableau
(un cadre vide s'affiche tant que le fichier n'existe pas).

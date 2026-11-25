# Notifications par e-mail — EcoSymbio

## Ce qui est envoyé, à qui

| Événement | Destinataire | Contenu |
|---|---|---|
| Nouvelle opportunité | les deux entreprises | matière, quantité, score, distance en tranche ; **aucune identité** |
| Réponse d'une partie (intérêt, acceptation, refus) | l'**autre** partie seulement | formulation anonyme |
| Accord des deux parties | les deux | identité et coordonnées **seulement si** le niveau de divulgation retenu est 2 |
| Échange réalisé | les deux | quantité et impact CO₂ estimé (étiqueté « estimation ») |

Règle : un e-mail ne révèle jamais plus que le portail au même moment. Une entreprise peut se désinscrire
(case « E-mail notifications » de sa fiche) ; une entreprise sans adresse est ignorée sans erreur.

## Comment l'envoi fonctionne

1. L'événement métier crée un `mail.mail` (file d'attente Odoo).
2. **Nouveau (0.7.1)** : le module demande aussitôt à la tâche planifiée « Mail: Email Queue Manager » de passer
   (`ir.cron._trigger`). Sans cela, Odoo 17 ne vide la file qu'**une fois par heure** : un utilisateur aurait attendu
   jusqu'à une heure sa notification.
3. La tâche remet le message au serveur sortant (`ir.mail_server`) ; un mail qui échoue reste en état « exception »
   avec sa cause (Paramètres techniques > E-mails > E-mails) et peut être renvoyé depuis la liste.

## Mise en service (à faire par l'administrateur, une fois)

1. *Paramètres > Paramètres techniques > E-mails > Serveurs d'e-mails sortants* : renseigner le serveur SMTP réel
   (hôte, port, chiffrement, identifiants). Pour Gmail ou Office 365, utiliser un mot de passe d'application.
2. *Paramètres > Général > Paramètres* : activer les alias e-mail et fixer le domaine, pour que l'expéditeur soit une
   adresse que votre serveur accepte (sinon le serveur peut refuser l'expéditeur).
3. Vérifier `web.base.url` (les liens des e-mails pointent vers lui).
4. Ouvrir la fiche d'une entreprise (utilisateur gestionnaire EcoSymbio) > onglet EcoSymbio > bouton
   **« Send a test e-mail to me »** : un vrai message part immédiatement vers l'adresse de l'utilisateur connecté, et
   la notification affichée dit si le serveur sortant l'a accepté ou pourquoi il l'a refusé.

## Ce qui est vérifié, et ce qui ne l'est pas

* **Vérifié automatiquement** (tests Odoo) : contenu, destinataires, anonymat avant accord, désinscription, déclenchement
  de la tâche d'envoi, bouton de test (succès et échec simulé du serveur).
* **Vérifié de bout en bout** par `scripts/smtp_check.py` : l'ensemble de la chaîne jusqu'au protocole SMTP, contre un
  serveur de capture local (127.0.0.1) — rien ne sort de la machine.
* **Non vérifié ici** : la livraison par *votre* serveur SMTP réel (identifiants, filtrage anti-spam, SPF/DKIM du
  domaine expéditeur). Seul le bouton de test, exécuté chez vous, peut le confirmer.

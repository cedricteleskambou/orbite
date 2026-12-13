# Cahier des charges d’Orbite

## Résultat attendu

Orbite aide à terminer une tâche prioritaire sur Omarchy avec Hyprland. Le logiciel fonctionne sans abonnement et conserve les données sur la machine. La première version cible Linux et sépare le moteur des règles de son intégration au bureau.

## Parcours à vérifier

| Écran | Action et résultat observable |
| --- | --- |
| Aujourd’hui | Définir une priorité et un résultat attendu. Afficher le temps prévu, le temps de session et le nombre de tâches terminées. |
| Planification | Créer une tâche datée et la déplacer entre les jours de la semaine. Réutiliser les accès du projet après confirmation. |
| Focus | Choisir une durée et les seules ressources autorisées. Maintenir les règles pendant la pause et rétablir le bureau à la fin. |
| Interruptions | Capturer une idée au clavier. Planifier sa reprise ou justifier une exception limitée dans le temps. |
| Statistiques | Afficher la durée active, le nombre d’ouvertures et les tentatives bloquées. Séparer les résultats déclarés de la durée des sessions. |
| Limites | Bloquer immédiatement une application ou un domaine. Appliquer les plafonds de durée et d’ouvertures à chaque journée locale. |
| Réglages | Activer séparément le suivi, la détection d’inactivité, le bureau dédié, le silence des notifications et le rituel du matin. |

## Périmètre de la session

La liste des accès distingue les classes des applications et les domaines des sites. Une adresse précise permet de consulter une vidéo sans ouvrir les autres pages de la plateforme. Les limites explicites priment sur les exceptions de session.

Le moteur mesure seulement la fenêtre active et regroupe les durées par domaine sur les navigateurs associés. Chaque profil exige une extension activée par son propriétaire. Le service conserve le décompte des usages sans enregistrer les titres des fenêtres ni les adresses de navigation dans le journal d’activité.

Orbite suggère les ressources par des règles locales et propose un modèle Ollama en option. Seule la validation du formulaire fixe les autorisations. Une sortie de secours permet de retrouver les applications en cas d’erreur.

## Conditions de livraison

La distribution fournit une installation réversible et le lancement depuis le menu. Le widget indique la tâche et la durée restante tandis que le raccourci ouvre la capture rapide. Le logiciel respecte le thème du bureau et conserve les réglages existants.

Les tests couvrent le moteur, le stockage, la communication locale, les navigateurs et le parcours graphique. Le dépôt public contient le code source, la licence, les instructions d’installation, les limites connues et les procédures de dépannage. Les données de développement et les paramètres personnels restent hors du dépôt.

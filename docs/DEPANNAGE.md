# Diagnostic local

## L’application ne démarre pas

Orbite démarre sans navigateur ni extension. Si la fenêtre ne s’ouvre pas, lancer depuis un terminal de la session graphique pour lire l’erreur :

```sh
~/.local/bin/orbite show
```

- `command not found` ou fichier absent : relancer `make install` depuis le dossier d’Orbite.
- Lien cassé : le dossier du code a été déplacé ou supprimé. Le remettre en place, ou exécuter `make uninstall` puis `make install` depuis le nouvel emplacement.
- Module `gi` ou WebKit manquant : réinstaller les dépendances listées dans le [README](../README.md).

Contrôler ensuite la compilation et la fenêtre :

```sh
make
/usr/bin/python3 tests/smoke.py
```

Ce contrôle lance le service et la fenêtre dans un environnement temporaire. Le message `WebKit: OK` confirme le premier échange entre la page et le service.

Si le service n’a pas démarré à l’installation, l’interface le lance à la demande. Pour l’état du service installé :

```sh
systemctl --user status orbite.service
```

## L’installation refuse ou ignore un fichier

- `installer en tant qu'utilisateur, sans sudo` : relancer sans `sudo`. Orbite n’a besoin d’aucun privilège administrateur, sauf pour `pacman`.
- `~/.local/bin/orbite existe déjà et n'appartient pas à Orbite` : renommer ou retirer ce fichier après vérification, puis relancer.
- `conservé (déjà présent, non géré)` ou `refusé (lien symbolique)` : le fichier existant reste intact et Orbite ne le gère pas. Le retirer manuellement pour laisser Orbite le créer.
- `raccourci ignoré` : ni `~/.config/hypr/bindings.lua` ni `bindings.conf` n’existe. Lancer `orbite capture` ou créer le raccourci soi-même.

## Retirer le widget ou le raccourci

Pour revenir en arrière sur `--widget` ou `--shortcut`, retirer d’abord **Orbite** de la barre depuis les réglages du shell, puis :

```sh
make uninstall
make install
hyprctl reload
```

`make uninstall` retire le lien du widget et le bloc balisé du raccourci ; `make install` sans option réinstalle le reste. Si le bloc de raccourci a été modifié à la main, il est conservé et signalé : supprimer alors les lignes entre `>>> orbite` et `<<< orbite <<<`.

## Les mesures restent vides

Activer le suivi dans les réglages et utiliser une autre application pendant quelques secondes. Revenir à **Statistiques** et sélectionner la journée en cours. Orbite exclut sa propre fenêtre de la mesure.

## Le navigateur apparaît sans détail par domaine

Ce comportement est normal sans extension : la durée est comptée pour le navigateur entier. Pour le détail par site, charger l’extension dans chaque profil concerné selon le [guide des navigateurs](NAVIGATEURS.md), puis ouvrir un onglet web ordinaire.

Si l’extension est chargée mais rien ne remonte :

- le profil a été créé après `make install` : relancer `make install` pour poser le manifeste du pont ;
- l’extension Firefox ou Zen est temporaire : la recharger après chaque redémarrage du navigateur ;
- le dossier du code a changé : le manifeste pointe vers l’ancien emplacement, relancer `make install`.

## Variables de session absentes du service

Vérifier que le service reçoit les variables de Hyprland et de Wayland.

```sh
systemctl --user show-environment | cut -d= -f1 | grep -E 'HYPRLAND_INSTANCE_SIGNATURE|WAYLAND_DISPLAY'
```

Si une variable manque dans le service alors que le terminal la possède, importer seulement les variables graphiques puis redémarrer le service hors session de concentration.

```sh
systemctl --user import-environment WAYLAND_DISPLAY HYPRLAND_INSTANCE_SIGNATURE
systemctl --user restart orbite.service
```

## Une ressource utile est bloquée

Vérifier le nom de classe ou le domaine dans la liste des accès. Une règle quotidienne ou un blocage temporaire est prioritaire. Une exception de session, avec justification, donne accès à une ressource oubliée.

La commande `orbite stop` demande l’arrêt depuis un terminal (ou **Demander l’arrêt** dans le menu). Le blocage est levé dix minutes plus tard et `orbite continue` annule la demande. `orbite status` affiche le statut et peut révéler le nom de la tâche sur un écran partagé.

```sh
orbite stop
orbite status
```

Si une limite empêche encore le travail, arrêter le service, puis modifier la règle après redémarrage. Cet arrêt suspend aussi le suivi d’activité.

```sh
systemctl --user stop orbite.service
```

## Un réseau se ferme avant la fin du travail

Chaque réseau dispose de [15 minutes par jour](GARDE.md#limite-quotidienne), sans réglage ; arrêter Orbite ne rend pas de temps.

## Limites connues

Avec le [garde système](GARDE.md), les réseaux sociaux restent bloqués dans tous les navigateurs, même si le service Orbite est arrêté. Sans lui, une extension désactivée, une fenêtre privée, un autre navigateur ou l’arrêt du service contournent le blocage. Détails dans le [guide de confidentialité](CONFIDENTIALITE.md).

## Préparer un signalement

Indiquer la version d’Orbite et celle de Hyprland. Décrire les étapes avec une tâche fictive et copier seulement le message d’erreur utile. Retirer chemins locaux et noms de comptes avant de publier.

```sh
git rev-parse --short HEAD
hyprctl version | head -1
```

Sans Git, indiquer le nom du tag de l’archive téléchargée.

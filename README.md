# Orbite

Orbite organise une journée de travail autour d’une priorité sur Omarchy et Hyprland. L’application associe le temps actif à chaque logiciel ou domaine et affiche séparément les résultats des sessions de concentration.

![Préparer une session dans Orbite](docs/orbite.png)

## Installation sur Omarchy

Orbite est une application de bureau autonome : fenêtre GTK 3, moteur WebKitGTK 4.1 intégré, données SQLite gérées par Python, petit programme Wayland pour détecter l’inactivité. Elle démarre sans navigateur, sans extension, sans compte et sans modèle de langage. Les modules de navigateur sont facultatifs et servent uniquement au détail par domaine.

Installer les dépendances depuis un terminal de la session graphique.

```sh
sudo pacman -S --needed git python python-gobject gtk3 webkit2gtk-4.1 gcc make wayland wayland-protocols
```

Placer le code dans un dossier permanent : le lanceur, le service et le pont des navigateurs pointent vers ce dossier. Le déplacer ou le supprimer casse l’installation.

Avec Git, copier l’adresse HTTPS du dépôt via le bouton **Code**.

```sh
read -r -p 'URL HTTPS du dépôt Orbite : ' repo
git clone "$repo" orbite
cd orbite
make install
```

Sans Git, télécharger l’archive `.tar.gz` d’un tag depuis la page des versions, puis l’extraire dans un dossier permanent.

```sh
mkdir -p ~/Applications/orbite
tar -xzf orbite-*.tar.gz -C ~/Applications/orbite --strip-components=1
cd ~/Applications/orbite
make install
```

`make install` compile le détecteur d’inactivité puis exécute `scripts/install.py` sans `sudo` (refusé en root). Le script pose, pour l’utilisateur courant :

- le lien `~/.local/bin/orbite` (annulation si ce fichier existe déjà et n’appartient pas à Orbite) ;
- l’entrée de menu `~/.local/share/applications/orbite.desktop` et l’icône ;
- le service `~/.config/systemd/user/orbite.service`, activé et démarré (omis avec `python3 scripts/install.py --no-service`) ;
- le manifeste du pont local dans chaque profil Chromium, Chrome, Brave, Edge, Vivaldi, Firefox, LibreWolf ou Zen déjà présent.

Un fichier existant non créé par Orbite n’est jamais écrasé. Chaque fichier posé est consigné dans `~/.local/share/orbite/install.json`.

Ouvrir ensuite **Orbite** depuis le menu des applications ou exécuter `~/.local/bin/orbite`. Le menu propose aussi **Capture rapide** et **Sortie de secours**. Si `~/.local/bin` manque au `PATH`, le script l’indique : utiliser alors le chemin complet. Le suivi reste désactivé tant qu’il n’est pas activé dans **Réglages**. Pour le détail par site, suivre le [guide des navigateurs](docs/NAVIGATEURS.md).

## Options Omarchy

Pour ajouter le widget de barre et le raccourci de capture rapide, relancer le script d’installation avec ces options.

```sh
python3 scripts/install.py --widget --shortcut
omarchy plugin enable orbite.focus --section right
hyprctl reload
hyprctl configerrors
```

`--widget` crée le lien `~/.config/omarchy/plugins/orbite.focus`. `--shortcut` ajoute un bloc balisé à `~/.config/hypr/bindings.lua` ou, à défaut, `bindings.conf` ; sans l’un de ces fichiers, le raccourci est ignoré. Vérifier que la barre affiche **Orbite** (clic gauche pour ouvrir, clic droit pour la capture rapide) et que `hyprctl configerrors` ne signale rien. **Super + Ctrl + Maj + O** ou `orbite capture` note une idée. Le rituel du matin, le délai anti-rechute et le bureau dédié sont facultatifs dans les réglages.

## Première session

1. Ouvrir **Aujourd’hui** puis **Nouvelle tâche** (ou démarrer en un clic depuis **Lancement rapide** : *Contenu · ChatGPT*, *Développement*, *Sans réseaux sociaux*). Saisir un résultat observable et une estimation en minutes.
2. Sélectionner les ressources nécessaires puis vérifier chaque proposition. Un domaine autorise ses sous-domaines, `=domaine` cible l’hôte exact, une adresse terminée par `*` autorise un préfixe de chemin et une adresse complète limite l’accès à cette page.
3. Enregistrer la tâche puis ouvrir **Focus** pour vérifier les autorisations.
4. Démarrer la session et noter les idées à traiter plus tard dans **Interruptions**. Une pause suspend le décompte ; les restrictions restent actives et les dialogues système (sélecteur de fichiers) restent utilisables.
5. Terminer la session et indiquer le résultat atteint. **Statistiques** sépare résultats déclarés et durées mesurées.

Exemple : tâche « Relire le chapitre 3 et envoyer les corrections », 45 minutes, accès autorisés `docs.example.org` et l’application de traitement de texte. Pendant la session, une idée sur un autre projet va dans **Interruptions** via **Super + Ctrl + Maj + O**. En fin de session, déclarer « chapitre relu, corrections envoyées » ; **Statistiques** affiche les 45 minutes et le temps réellement passé dans chaque application.

Le suivi d’activité commence après activation dans **Réglages** et mesure uniquement la fenêtre au premier plan. Le premier relevé apparaît après quelques secondes passées dans une autre application.

## Fonctionnement

| Élément | Comportement |
| --- | --- |
| Planification | Une priorité par jour, une vue de la semaine et des profils de lancement rapide en un clic |
| Focus | Mode liste blanche stricte ou mode focus souple (blocage des distractions seules), exceptions temporaires et délai anti-rechute optionnel (10 s) |
| Interruptions | Une note rapide puis une décision de planification |
| Limites | Durée quotidienne, nombre d’ouvertures, blocage immédiat, pack réseaux sociaux en un clic et exclusions de sous-domaines (ex. `studio.youtube.com`) |
| Statistiques | Temps actif, répartition des usages (avec icônes locales y compris Zen) et bilans sur un jour, sept jours ou trente jours |
| Apparence | Fond noir pur ou blanc pur selon le mode clair ou sombre d’Omarchy, avec le rouge, le bleu, le jaune et le vert d’Orbite |

Une ouverture correspond à un passage observé vers une application ou un domaine. Le service regroupe les secondes consécutives sur la même source. Les changements plus rapides que l’échantillonnage peuvent lui échapper.

## Assistant local

Les règles intégrées proposent des accès selon le titre de la tâche. Un projet déjà enregistré reprend sa dernière liste. Pour utiliser Ollama, saisir dans les réglages le nom d’un modèle local déjà téléchargé. Si Ollama échoue, les règles intégrées prennent le relais.

## Vérifier le projet

Installer aussi Node.js pour le contrôle syntaxique JavaScript. Exécuter depuis la racine du dépôt, dans la session graphique.

```sh
make
make test
/usr/bin/python3 tests/smoke.py
```

Les tests automatisés utilisent des dossiers temporaires. Le contrôle graphique ouvre brièvement la fenêtre native puis vérifie que le service répond.

## Mise à jour et retrait

Terminer la session en cours. Avec Git, depuis la branche principale :

```sh
git pull --ff-only
make install
systemctl --user restart orbite.service
```

Avec une archive, extraire le nouveau tag dans le même dossier (en écrasant les fichiers), puis lancer les deux dernières commandes.

Pour retirer Orbite : quitter la fenêtre, désactiver le widget dans la barre s’il a été installé, puis depuis le dossier d’Orbite :

```sh
make uninstall
```

Le retrait arrête et désactive le service, puis supprime uniquement les éléments consignés au registre : lien, entrée de menu, icône, service, manifestes du pont, lien du widget et bloc de raccourci. Un fichier modifié depuis l’installation est conservé et signalé. Les modules chargés dans les navigateurs se retirent à la main depuis chaque navigateur. Le dossier du code peut ensuite être supprimé.

Les tâches et les mesures restent sur le disque. Le [guide de confidentialité](docs/CONFIDENTIALITE.md) indique leur emplacement.

## Ressources

- [Parcours et critères de validation](docs/SPECIFICATION.md)
- [Données conservées et limites du blocage](docs/CONFIDENTIALITE.md)
- [Diagnostic et sortie de secours](docs/DEPANNAGE.md)
- [Signalement confidentiel](SECURITY.md)

## Licence

La [licence MIT](LICENSE) couvre le code d’Orbite. Les [icônes Lucide](web/LICENSE-lucide) conservent leurs mentions de licence.

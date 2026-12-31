# Données locales et limites de protection

## Ce qui reste sur le poste

Orbite utilise une base SQLite dans `$XDG_DATA_HOME/orbite/history.sqlite3`. Si la variable est vide, le dossier de données par défaut est `~/.local/share/orbite`. La base contient les tâches, les notes, les profils de projet, les règles et les bilans.

Le suivi est facultatif et désactivé au premier lancement. Quand il est actif, le moteur agrège les durées et les ouvertures par heure locale. Il distingue les classes des applications et les domaines visités. Le navigateur source reste associé au domaine.

L’extension envoie l’adresse de la page active au service local pour vérifier les accès. Le journal des usages conserve seulement le domaine. Les liens saisis dans les autorisations et les exceptions figurent dans les données du projet ou de la session. Éviter les liens de connexion et les adresses contenant un jeton.

Le bouton d’effacement des mesures conserve les tâches et les bilans. `make uninstall` conserve tout le dossier de données pour permettre une réinstallation. Pour tout effacer, exécuter `make uninstall`, puis supprimer ce dossier.

## Qui peut lire ces informations

Le service écoute sur une socket Unix privée dans le répertoire d’exécution du compte. Un processus du même compte peut lire la base et communiquer avec le service. Orbite conserve la base en clair sur le disque. Le widget peut afficher le titre de la tâche pendant un partage d’écran.

Avec le [garde système](GARDE.md), l’ordinateur lit le nom du site à l’ouverture de chaque connexion chiffrée, jamais son contenu. Il ne garde que le nombre de secondes par réseau social et par jour, pendant huit jours. Le module transmet au service local le nom et le titre des onglets de ces réseaux, sans les enregistrer.

Le formulaire de commentaire écrit le texte dans le fichier privé `feedback.txt` du dossier de données. Si le service reçoit la variable `ORBITE_RETOUR=1`, il transmet le chemin de ce fichier à la commande locale `retour`.

## Assistant facultatif

Les profils et les règles locales fonctionnent hors ligne. Le choix d’un modèle envoie à Ollama le titre de la tâche et un catalogue de ressources sur la boucle locale. Le catalogue prédéfini exclut les classes des fenêtres ouvertes. Le modèle renvoie des indices dans cette liste. Le formulaire permet de corriger les propositions avant la session.

Orbite utilise le service local configuré sur le port 11434. Choisir un modèle téléchargé sur le poste et vérifier la configuration de ce service avant de saisir des données confidentielles. Un service local peut lui-même utiliser un fournisseur distant.

## Limites du blocage

Orbite facilite le retour à la tâche. Un accès interdit peut apparaître brièvement avant la redirection. Une extension désactivée, une autre session système ou un navigateur incompatible peuvent empêcher le filtrage. La fermeture du service interrompt la protection.

Le mode silencieux repose sur le réglage global du bureau. Il peut masquer une notification urgente. La prise en charge des appels prioritaires dépend du logiciel de communication et reste hors de cette version.

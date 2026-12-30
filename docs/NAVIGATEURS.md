# Associer un navigateur

Cette étape est facultative. Orbite fonctionne sans extension ; sans elle, le temps passé dans un navigateur est compté pour le navigateur entier. L’extension ajoute le détail par domaine et le blocage des sites.

Le [garde système](GARDE.md) installe le module tout seul dans Ardia, Chromium, Chrome, Brave, Edge, Vivaldi et Zen. Les étapes ci-dessous servent uniquement sans le garde.

Chaque profil a besoin de sa propre extension, chargée à la main. `make install` pose le pont local (`io.orbite.bridge.json`) dans chaque profil Chromium, Chrome, Brave, Edge, Vivaldi, Firefox, LibreWolf ou Zen existant. Pour un navigateur installé ensuite, relancer `make install`. Le retrait des extensions se fait depuis chaque navigateur ; `make uninstall` ne retire que le pont.

## Chromium

1. Lancer Orbite puis ouvrir **Réglages** et **Afficher les extensions**. Repérer le dossier `chromium` et le conserver à cet emplacement.
2. Ouvrir `chrome://extensions` puis activer le mode développeur.
3. Choisir **Charger l’extension non empaquetée** puis sélectionner le dossier `chromium` qui contient le manifeste.
4. Afficher un site ordinaire pendant quelques secondes et ouvrir ensuite **Statistiques** dans Orbite. Si le suivi est activé, le domaine doit apparaître avec sa durée.

Certaines éditions de Chrome limitent le chargement des extensions locales. La présence du connecteur dans le dossier personnel ne garantit pas que le navigateur autorise le module.

## Zen et Firefox

1. Ouvrir `about:debugging#/runtime/this-firefox` dans le profil à associer.
2. Choisir **Charger un module complémentaire temporaire** puis ouvrir `manifest.json` dans le dossier `firefox` des extensions d’Orbite.
3. Si le navigateur le demande, accorder l’accès à YouTube pour masquer les suggestions autour des vidéos autorisées.
4. Refaire le contrôle de durée avec un site ordinaire.

Cette méthode charge une extension temporaire. Elle exige un nouveau chargement après chaque redémarrage du navigateur. Le projet distribue ses sources sans signature de boutique.

## Contrôler la liaison

Créer dans **Limites** une règle temporaire sur `example.org` pendant une minute. Le navigateur doit afficher la page de blocage sur ce domaine et permettre la consultation des autres sites. Supprimer ensuite la règle et réessayer la navigation.

Le service observe les transitions entre onglets actifs. Les pages internes du navigateur et les fenêtres privées échappent au suivi par domaine. Les classes des navigateurs peuvent toutefois apparaître dans les mesures des applications si le service ignore la page active.

## Comprendre les accès demandés

| Accès | Usage |
| --- | --- |
| Onglets | Obtenir l’adresse de l’onglet au premier plan et le rediriger si une règle le demande |
| Messagerie native | Interroger le service local par un processus du navigateur |
| Stockage local | Conserver un identifiant aléatoire du profil |
| Alarmes | Relancer les contrôles après la mise en veille du module |
| Pages YouTube | Masquer les recommandations en mode vidéo seule |

Une vidéo autorisée peut nécessiter une connexion préalable au compte. Le masquage dépend des éléments présents dans la page et peut changer avec le site. Les restrictions visent la navigation au premier plan et ne coupent pas automatiquement le son des onglets en arrière-plan.

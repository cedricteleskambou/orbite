# Garde système

Le garde étend le blocage à tout l’ordinateur pendant une session, un minuteur ou après le temps quotidien permis : navigateurs présents et futurs, applications et outils en ligne de commande. Il fonctionne à part d’Orbite, avec les droits système.

## Installer et retirer

```sh
sudo garde/installer.sh
sudo garde/installer.sh --retirer
```

Le retrait est refusé tant que les limites quotidiennes ne sont pas levées (voir [Limite quotidienne](#limite-quotidienne)). Relancer la première commande après une mise à jour du dossier `garde`. Il faut systemd 258 ou plus récent, `iptables` et `ss`.

## Ce qui est bloqué

La liste se trouve dans `SOCIAL_DOMAINS` et `SOCIAL_ALIASES` (`orbite/core.py`). Les messageries WhatsApp, Telegram et Signal n’y figurent pas. YouTube Studio et Meta Business restent ouverts avec le profil « Sans réseaux sociaux ». Un réseau choisi comme ressource de la tâche avant le départ reste ouvert.

## Page de blocage dans les navigateurs

L’installation impose aussi le module Orbite à Ardia, Chromium, Chrome, Brave, Edge, Vivaldi et Zen, sans chargement à la main. Il remplace la page affichée dès le départ d’une session, même si le navigateur la gardait en mémoire. Firefox refuse les modules non signés : le blocage y reste complet, mais sans cette page. Relancer l’installation après une modification du dossier `extensions` ou l’ajout de Zen, puis `python3 scripts/install.py`.

## Fonctionnement

1. Le résolveur du système répond que les domaines bloqués n’existent pas.
2. Le pare-feu refuse toute connexion qui annonce un de ces noms, y compris à travers un proxy classique.
3. Le garde refuse en permanence les nouvelles connexions QUIC (HTTP/3) et les résolveurs chiffrés externes connus, car ils masqueraient le nom du site. Un VPN WireGuard continue de fonctionner, même sur le port 443.
4. Le garde vérifie ses règles toutes les cinq secondes et reprend le verrou après un redémarrage.

Un verrou de session ne peut que s’allonger. Sa levée anticipée attend dix minutes.

## Limite quotidienne

Chacun des douze réseaux de la liste dispose de 15 minutes par jour, sans réglage. WhatsApp, Signal et Telegram ne sont pas concernés. `studio.youtube.com`, `business.facebook.com` et `accounts.youtube.com` restent toujours libres.

Le garde, qui a les droits système, compte le temps :

- Orbite lui signale les réseaux affichés ou audibles ;
- le trafic d’un navigateur fait foi quand Orbite se tait, ne voit pas l’onglet (fenêtre privée) ou que le navigateur n’a pas le module ;
- une vidéo YouTube lue dans une autre page compte comme YouTube, sauf dans YouTube Studio.

Un changement d’heure à la main ne donne rien. Le compte repart à zéro à minuit UTC. Une fois les 15 minutes atteintes, le réseau se ferme jusqu’au lendemain.

Pour débloquer, saisir cinq fois le mot de passe administrateur depuis l’onglet **Limites**. Huit heures au moins séparent deux saisies. Si plus de 24 heures passent entre deux saisies, la série recommence. La cinquième lève les limites pendant 24 heures, puis elles reviennent seules. Le retrait du garde n’est accepté que pendant ces 24 heures.

Une mise à jour avec le mot de passe administrateur (`sudo garde/installer.sh`) conserve les compteurs.

## Limites connues

Un VPN ou Tor dans un navigateur sans le module, un proxy lui-même chiffré, un programme écrit pour imiter Orbite ou les droits administrateur contournent le garde. Sans le module, un site déjà visité peut afficher une page gardée par le navigateur, sans contenu nouveau.

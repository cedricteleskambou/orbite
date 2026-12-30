# Garde système

Le garde étend le blocage à tout l’ordinateur pendant une session ou un minuteur : navigateurs présents et futurs, applications et outils en ligne de commande. Il fonctionne à part d’Orbite, avec les droits système.

## Installer et retirer

```sh
sudo garde/installer.sh
sudo garde/installer.sh --retirer
```

Relancer la première commande après une mise à jour du dossier `garde`. Il faut systemd 258 ou plus récent, `iptables` et `ss`.

## Ce qui est bloqué

La liste se trouve dans `SOCIAL_DOMAINS` et `SOCIAL_ALIASES` (`orbite/core.py`). Les messageries WhatsApp, Telegram et Signal n’y figurent pas. YouTube Studio et Meta Business restent ouverts avec le profil « Sans réseaux sociaux ». Un réseau choisi comme ressource de la tâche avant le départ reste ouvert.

## Page de blocage dans les navigateurs

L’installation impose aussi le module Orbite à Ardia, Chromium, Chrome, Brave, Edge, Vivaldi et Zen, sans chargement à la main. Il remplace la page affichée dès le départ d’une session, même si le navigateur la gardait en mémoire. Firefox refuse les modules non signés : le blocage y reste complet, mais sans cette page. Relancer l’installation après une modification du dossier `extensions` ou l’ajout de Zen, puis `python3 scripts/install.py`.

## Fonctionnement

1. Le résolveur du système répond que les domaines bloqués n’existent pas.
2. Le pare-feu refuse toute connexion qui annonce un de ces noms, y compris à travers un proxy classique.
3. Les autres résolveurs et le protocole QUIC sont coupés pendant la session, car ils masqueraient le nom du site.
4. Le garde vérifie ses règles toutes les cinq secondes et reprend le verrou après un redémarrage.

Un verrou de session ne peut que s’allonger. Sa levée anticipée attend dix minutes.

## Limites connues

Un VPN, un proxy lui-même chiffré ou les droits administrateur contournent le garde. Sans le module, un site déjà visité peut afficher une page gardée par le navigateur, sans contenu nouveau.

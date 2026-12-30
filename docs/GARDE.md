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

## Fonctionnement

1. Le résolveur du système répond que les domaines bloqués n’existent pas.
2. Le pare-feu refuse toute connexion qui annonce un de ces noms, y compris à travers un proxy classique.
3. Les autres résolveurs et le protocole QUIC sont coupés pendant la session, car ils masqueraient le nom du site.
4. Le garde vérifie ses règles toutes les cinq secondes et reprend le verrou après un redémarrage.

Un verrou de session ne peut que s’allonger. Sa levée anticipée attend dix minutes.

## Limites connues

Un VPN, un proxy lui-même chiffré ou les droits administrateur contournent le garde. Un site déjà visité peut afficher une page vide gardée par le navigateur, sans contenu nouveau.

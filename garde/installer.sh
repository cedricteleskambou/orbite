#!/bin/bash
# Installe ou retire le garde d'Orbite. À lancer avec sudo, depuis le compte à protéger.
set -euo pipefail
ici=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ "$(id -u)" = 0 ] || { echo "Lancer avec sudo." >&2; exit 1; }
if [ "${1:-}" = "--retirer" ]; then
  if [ -f /usr/local/lib/orbite/limite.py ] &&
    ! /usr/bin/python3 -I /usr/local/lib/orbite/garde.py --retirable; then
    echo "Retrait refusé : cinq saisies du mot de passe, espacées de huit heures, sont requises." >&2
    exit 1
  fi
  systemctl disable orbite-garde.service || true
  # Le service refuse l'arrêt tant que son fichier existe.
  rm -f /etc/systemd/system/orbite-garde.service
  systemctl daemon-reload
  systemctl stop orbite-garde.service || true
  rm -f /usr/local/lib/orbite/{garde.py,limite.py,code} \
    /usr/share/polkit-1/actions/io.orbite.garde.policy
  rm -rf /var/lib/orbite-garde /usr/local/share/orbite
  for f in chromium opt/chrome brave opt/edge opt/vivaldi; do
    rm -f "/etc/$f/policies/managed/orbite.json" "/etc/$f/native-messaging-hosts/io.orbite.bridge.json"
  done
  rmdir /usr/local/lib/orbite 2>/dev/null || true
  # Seul le module Orbite est retiré des réglages de Zen.
  /usr/bin/python3 -I - <<'PY'
import json, pathlib
p = pathlib.Path("/etc/zen/policies/policies.json")
if p.is_file():
    d = json.loads(p.read_text())
    d["policies"].get("ExtensionSettings", {}).pop("orbite@local.invalid", None)
    p.write_text(json.dumps(d, indent=2))
PY
  systemctl daemon-reload
  echo "Garde retiré."
  exit 0
fi
uid=${SUDO_UID:?Lancer avec sudo depuis le compte à protéger}
[ "$uid" != 0 ] || { echo "Compte invalide." >&2; exit 1; }
for outil in iptables-restore ip6tables-restore ss resolvectl openssl; do
  command -v "$outil" >/dev/null || { echo "Outil manquant : $outil" >&2; exit 1; }
done
# La version en place est gardée le temps de vérifier que la nouvelle répond.
avant=$(mktemp -d)
cp -a /usr/local/lib/orbite/*.py "$avant/" 2>/dev/null || true
install -D -o root -g root -m 0755 "$ici/garde.py" /usr/local/lib/orbite/garde.py
install -o root -g root -m 0644 "$ici/limite.py" /usr/local/lib/orbite/limite.py
install -o root -g root -m 0755 "$ici/code" /usr/local/lib/orbite/code
install -D -o root -g root -m 0644 "$ici/io.orbite.garde.policy" \
  /usr/share/polkit-1/actions/io.orbite.garde.policy
tmp=$(mktemp)
sed "s/@UID@/$uid/" "$ici/orbite-garde.service" > "$tmp"
install -o root -g root -m 0644 "$tmp" /etc/systemd/system/orbite-garde.service
rm -f "$tmp"
# Module imposé aux navigateurs de la famille Chromium, présents et futurs.
/usr/bin/python3 -I "$ici/module.py" "$ici/../extensions/chromium" /usr/local/share/orbite \
  /var/lib/orbite-garde/module.pem "$(realpath "$ici/../bin/orbite-native")" /etc
systemctl daemon-reload
systemctl enable orbite-garde.service
# Le service refuse l'arrêt : il est interrompu, puis repart seul avec la nouvelle version.
systemctl kill --kill-whom=main -s TERM orbite-garde.service 2>/dev/null || true
repond() {
  for _ in $(seq 20); do
    sleep 1
    /usr/bin/python3 -I /usr/local/lib/orbite/garde.py --status >/dev/null 2>&1 && return 0
  done
  return 1
}
sleep 4
systemctl start orbite-garde.service
if ! repond; then
  echo "Le nouveau garde ne répond pas : retour à la version précédente." >&2
  [ -f "$avant/garde.py" ] && install -o root -g root -m 0755 "$avant/garde.py" /usr/local/lib/orbite/garde.py
  [ -f "$avant/limite.py" ] && install -o root -g root -m 0644 "$avant/limite.py" /usr/local/lib/orbite/limite.py
  systemctl kill --kill-whom=main -s TERM orbite-garde.service || true
  rm -rf "$avant"
  exit 1
fi
rm -rf "$avant"
echo "Garde actif."

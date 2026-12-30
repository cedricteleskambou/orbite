#!/bin/bash
# Installe ou retire le garde d'Orbite. À lancer avec sudo, depuis le compte à protéger.
set -euo pipefail
ici=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ "$(id -u)" = 0 ] || { echo "Lancer avec sudo." >&2; exit 1; }
if [ "${1:-}" = "--retirer" ]; then
  systemctl disable --now orbite-garde.service || true
  rm -f /etc/systemd/system/orbite-garde.service /usr/local/lib/orbite/garde.py
  rm -rf /var/lib/orbite-garde
  rmdir /usr/local/lib/orbite 2>/dev/null || true
  systemctl daemon-reload
  echo "Garde retiré."
  exit 0
fi
uid=${SUDO_UID:?Lancer avec sudo depuis le compte à protéger}
[ "$uid" != 0 ] || { echo "Compte invalide." >&2; exit 1; }
for outil in iptables-restore ip6tables-restore ss resolvectl; do
  command -v "$outil" >/dev/null || { echo "Outil manquant : $outil" >&2; exit 1; }
done
install -D -o root -g root -m 0755 "$ici/garde.py" /usr/local/lib/orbite/garde.py
tmp=$(mktemp)
sed "s/@UID@/$uid/" "$ici/orbite-garde.service" > "$tmp"
install -o root -g root -m 0644 "$tmp" /etc/systemd/system/orbite-garde.service
rm -f "$tmp"
systemctl daemon-reload
systemctl enable orbite-garde.service
systemctl restart orbite-garde.service
systemctl is-active orbite-garde.service

#!/usr/bin/env python3
"""Installation utilisateur d'Orbite, sans sudo et réversible.

Chaque fichier posé est consigné dans un registre ; le retrait ne supprime
que ce qui figure au registre et n'a pas été modifié depuis. Les fichiers
existants appartenant à des tiers ne sont jamais écrasés, et les données
d'Orbite (tâches, réglages) ne sont jamais effacées.
"""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()


def xdg(var, default):
    value = os.environ.get(var, "")
    return Path(value) if value and Path(value).is_absolute() else HOME / default


DATA = xdg("XDG_DATA_HOME", ".local/share")
CONFIG = xdg("XDG_CONFIG_HOME", ".config")
BIN = HOME / ".local/bin"
REGISTRY = DATA / "orbite" / "install.json"

HOST = "io.orbite.bridge"
CHROMIUM_ID = "hpdehiffcemmapglaiabppieggjmiion"
GECKO_ID = "orbite@local.invalid"
WIDGET_ID = "orbite.focus"
MARK_BEGIN = ">>> orbite (géré par scripts/install.py) >>>"
MARK_END = "<<< orbite <<<"

# Identifiant du module imposé par le système (garde/module.py), propre à cet ordinateur.
MANAGED_ID = Path("/usr/local/share/orbite/identifiant")

CHROMIUM_DIRS = [
    "google-chrome",
    "google-chrome-beta",
    "chromium",
    "BraveSoftware/Brave-Browser",
    "microsoft-edge",
    "vivaldi",
]


def gecko_dirs():
    dirs = [
        base
        for base in (HOME / ".mozilla", HOME / ".librewolf", HOME / ".zen")
        if base.is_dir()
    ]
    if (CONFIG / "zen").is_dir() or (CONFIG / "mozilla/firefox").is_dir():
        if HOME / ".mozilla" not in dirs:
            dirs.append(HOME / ".mozilla")
    if (CONFIG / "zen").is_dir():
        dirs.append(CONFIG / "zen")
    return dirs


def private_dir(path):
    if not path.exists():
        path.mkdir(parents=True, mode=0o700)
        path.chmod(0o700)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def say(msg):
    print(f"orbite : {msg}")


class Registry:
    def __init__(self):
        try:
            self.items = json.loads(REGISTRY.read_text())
        except (OSError, ValueError):
            self.items = {}
        if not isinstance(self.items, dict):
            self.items = {}
        for key in ("files", "links", "blocks"):
            if not isinstance(self.items.get(key), dict):
                old = self.items.get(key)
                self.items[key] = {name: None for name in old} if isinstance(old, list) else {}

    def owns(self, path):
        known = self.items["files"].get(str(path))
        return (
            known is not None
            and path.is_file()
            and not path.is_symlink()
            and digest(path.read_bytes()) == known
        )

    def save(self):
        private_dir(REGISTRY.parent)
        tmp = REGISTRY.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps(self.items, indent=2, ensure_ascii=False))
        tmp.chmod(0o600)
        tmp.replace(REGISTRY)

    # Fichiers -----------------------------------------------------------
    def write(self, path, text, mode=0o644):
        data = text.encode()
        if path.is_symlink():
            say(f"refusé (lien symbolique) : {path}")
            return
        if path.exists():
            if not self.owns(path):
                say(f"conservé (déjà présent, non géré) : {path}")
                return
            if path.read_bytes() == data:
                return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".orbite-tmp")
        tmp.write_bytes(data)
        tmp.chmod(mode)
        tmp.replace(path)
        self.items["files"][str(path)] = digest(data)
        say(f"installé : {path}")

    def link(self, path, target):
        if path.is_symlink() and os.readlink(path) == str(target):
            self.items["links"][str(path)] = str(target)
            return
        if path.exists() or path.is_symlink():
            say(f"conservé (déjà présent, non géré) : {path}")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)
        self.items["links"][str(path)] = str(target)
        say(f"lien : {path} → {target}")

    def block(self, path, body, comment):
        """Ajoute un bloc balisé à un fichier de l'utilisateur, une seule fois."""
        if path.is_symlink():
            say(f"refusé (lien symbolique) : {path}")
            return
        text = path.read_text() if path.exists() else ""
        if MARK_BEGIN in text:
            return
        sep = "" if not text or text.endswith("\n") else "\n"
        chunk = f"{sep}{comment} {MARK_BEGIN}\n{body}\n{comment} {MARK_END}\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + chunk)
        self.items["blocks"][str(path)] = chunk
        say(f"raccourci ajouté : {path}")

    # Retrait ------------------------------------------------------------
    def remove(self):
        for name, known in list(self.items["files"].items()):
            path = Path(name)
            if path.is_file() and not path.is_symlink():
                if digest(path.read_bytes()) != known:
                    say(f"conservé (modifié depuis l'installation) : {path}")
                    continue
                path.unlink()
                say(f"retiré : {path}")
            del self.items["files"][name]
        for name, target in list(self.items["links"].items()):
            path = Path(name)
            if path.is_symlink() and os.readlink(path) == target:
                path.unlink()
                say(f"retiré : {path}")
            del self.items["links"][name]
        for name, chunk in list(self.items["blocks"].items()):
            path = Path(name)
            if path.is_file() and not path.is_symlink():
                text = path.read_text()
                if chunk and text.count(chunk) == 1:
                    path.write_text(text.replace(chunk, "", 1))
                    say(f"raccourci retiré : {path}")
                elif MARK_BEGIN in text or MARK_END in text:
                    say(f"conservé (bloc modifié ou incomplet) : {path}")
            del self.items["blocks"][name]


# Contenus ---------------------------------------------------------------
def desktop_quote(path):
    inner = str(path)
    for ch in ("\\", '"', "`", "$"):
        inner = inner.replace(ch, "\\" + ch)
    return '"' + inner.replace("\\", "\\\\").replace("%", "%%") + '"'


def systemd_quote(path):
    inner = str(path).replace("\\", "\\\\").replace('"', '\\"')
    return '"' + inner.replace("%", "%%").replace("$", "$$") + '"'


def desktop_entry():
    exe = desktop_quote(BIN / "orbite")
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Orbite\n"
        "GenericName=Focus\n"
        "Comment=Planifier la journée et protéger la concentration\n"
        f"Exec={exe} show\n"
        "Icon=orbite\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        "StartupWMClass=orbite\n"
        "Actions=capture;stop;\n\n"
        "[Desktop Action capture]\n"
        "Name=Capture rapide\n"
        f"Exec={exe} capture\n\n"
        "[Desktop Action stop]\n"
        "Name=Demander l’arrêt (10 min)\n"
        f"Exec={exe} stop\n"
    )


def service_unit():
    return (
        "[Unit]\n"
        "Description=Orbite : service local de concentration\n"
        "PartOf=graphical-session.target\n"
        "After=graphical-session.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart={systemd_quote(ROOT / 'bin/orbite')} service\n"
        "Restart=on-failure\n"
        "RestartSec=3\n"
        "Nice=10\n"
        "IOSchedulingClass=idle\n"
        "NoNewPrivileges=yes\n"
        "ProtectKernelTunables=yes\n"
        "ProtectKernelModules=yes\n"
        "ProtectControlGroups=yes\n"
        "RestrictSUIDSGID=yes\n"
        "LockPersonality=yes\n"
        "SystemCallArchitectures=native\n\n"
        "[Install]\n"
        "WantedBy=graphical-session.target\n"
    )


def native_manifest(kind):
    base = {
        "name": HOST,
        "description": "Pont local Orbite",
        "path": str(ROOT / "bin/orbite-native"),
        "type": "stdio",
    }
    if kind == "chromium":
        ids = [CHROMIUM_ID]
        if MANAGED_ID.is_file() and re.fullmatch("[a-p]{32}", MANAGED_ID.read_text().strip()):
            ids.append(MANAGED_ID.read_text().strip())
        base["allowed_origins"] = [f"chrome-extension://{i}/" for i in ids]
    else:
        base["allowed_extensions"] = [GECKO_ID]
    return json.dumps(base, indent=2) + "\n"


def shortcut_targets():
    """Fichier de raccourcis de l'utilisateur : Lua (Omarchy actuel) ou Hyprland."""
    command = f"{shlex.quote(str(BIN / 'orbite'))} capture"
    lua = CONFIG / "hypr" / "bindings.lua"
    if lua.exists():
        cmd = command.replace("\\", "\\\\").replace('"', '\\"')
        return (
            lua,
            f'o.bind("SUPER + CTRL + SHIFT + O", "Orbite capture rapide", "{cmd}")',
            "--",
        )
    conf = CONFIG / "hypr" / "bindings.conf"
    if conf.exists():
        return conf, f"bindd = SUPER CTRL SHIFT, O, Orbite capture rapide, exec, {command}", "#"
    return None, None, None


def systemctl(*args):
    if not shutil.which("systemctl"):
        return False
    return (
        subprocess.run(
            ["systemctl", "--user", *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def refresh_caches():
    for cmd in (
        ["update-desktop-database", str(DATA / "applications")],
        ["gtk-update-icon-cache", "-q", "-t", str(DATA / "icons/hicolor")],
    ):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# Actions ----------------------------------------------------------------
def install(args):
    if os.geteuid() == 0:
        raise SystemExit("orbite : installer en tant qu'utilisateur, sans sudo.")
    exe = BIN / "orbite"
    if (exe.exists() or exe.is_symlink()) and not (
        exe.is_symlink() and os.readlink(exe) == str(ROOT / "bin/orbite")
    ):
        raise SystemExit(
            f"orbite : {exe} existe déjà et n'appartient pas à Orbite ; installation annulée."
        )
    private_dir(DATA / "orbite")
    reg = Registry()
    reg.link(exe, ROOT / "bin/orbite")
    reg.write(
        DATA / "icons/hicolor/scalable/apps/orbite.svg",
        (ROOT / "web/orbite.svg").read_text(),
    )
    reg.write(DATA / "applications/orbite.desktop", desktop_entry())

    for name in CHROMIUM_DIRS:
        if (CONFIG / name).is_dir():
            reg.write(
                CONFIG / name / "NativeMessagingHosts" / f"{HOST}.json",
                native_manifest("chromium"),
            )
    if (DATA / "ardia-gpui/Chromium").is_dir():
        reg.write(
            DATA / "ardia-gpui/Chromium/NativeMessagingHosts" / f"{HOST}.json",
            native_manifest("chromium"),
        )
    for base in gecko_dirs():
        reg.write(base / "native-messaging-hosts" / f"{HOST}.json", native_manifest("gecko"))

    if args.widget:
        reg.link(CONFIG / "omarchy" / "plugins" / WIDGET_ID, ROOT / "widget")
        say("widget : l'ajouter à la barre depuis les réglages du shell (Orbite).")

    if args.shortcut:
        path, body, comment = shortcut_targets()
        if path:
            reg.block(path, body, comment)
        else:
            say("raccourci ignoré : aucun fichier de raccourcis utilisateur trouvé.")

    service = CONFIG / "systemd/user/orbite.service"
    if not args.no_service:
        reg.write(service, service_unit())
    reg.save()

    refresh_caches()
    if not args.no_service and reg.owns(service):
        if (
            systemctl("daemon-reload")
            and systemctl("reenable", "orbite.service")
            and systemctl("start", "orbite.service")
        ):
            say("service utilisateur actif.")
        else:
            say("service non démarré ; l'interface le lancera à la demande.")
    if str(BIN) not in os.environ.get("PATH", "").split(os.pathsep):
        say(f"astuce : ajouter {BIN} au PATH.")
    say("installation terminée. Retrait : make uninstall")


def remove(_args):
    if not REGISTRY.is_file():
        say("rien à retirer.")
        return
    reg = Registry()
    service = CONFIG / "systemd/user/orbite.service"
    owned = reg.owns(service)
    if owned:
        systemctl("disable", "--now", "orbite.service")
    reg.remove()
    if any(reg.items.values()):
        reg.save()
    else:
        REGISTRY.unlink(missing_ok=True)
    if owned:
        systemctl("daemon-reload")
    refresh_caches()
    say(f"retrait terminé. Données conservées dans {DATA / 'orbite'}.")


def main(argv=None):
    p = argparse.ArgumentParser(description="Installe Orbite pour l'utilisateur courant.")
    p.add_argument("--remove", action="store_true", help="retirer l'installation")
    p.add_argument("--widget", action="store_true", help="installer le widget de barre Omarchy")
    p.add_argument("--shortcut", action="store_true", help="ajouter Super+Ctrl+Shift+O")
    p.add_argument(
        "--no-service", action="store_true", help="ne pas installer le service systemd"
    )
    args = p.parse_args(argv)
    (remove if args.remove else install)(args)


if __name__ == "__main__":
    sys.exit(main())

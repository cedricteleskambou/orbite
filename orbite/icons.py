"""Icônes des Statistiques, résolues uniquement sur ce PC.

Applications : entrées .desktop et thème d'icônes du système.
Sites : cache d'icônes déjà présent dans les profils de navigateurs, ouvert en lecture
seule immuable (aucun verrou, aucune écriture). Seules les tables d'icônes sont lues,
filtrées sur le domaine déjà connu ; les tables de pages et l'historique ne le sont jamais.
Aucune requête réseau. Les résultats restent en mémoire du processus d'interface.
"""

import base64
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import quote

MAX_BYTES = 262144
MAX_ITEMS = 40
HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}\.)+[a-z]{2,63}")
APP = re.compile(r"[\w.+-]{1,80}")
_cache = {}
_desktop_index = None


def mime(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"\x00\x00\x01\x00":
        return "image/x-icon"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:3] == b"GIF":
        return "image/gif"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    head = data[:2048].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return "image/svg+xml"
    return None


def data_uri(data):
    if not data or len(data) > MAX_BYTES:
        return None
    data = bytes(data)
    kind = mime(data)
    return f"data:{kind};base64,{base64.b64encode(data).decode()}" if kind else None


def read(path):
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > MAX_BYTES or p.suffix == ".svgz":
            return None
        return data_uri(p.read_bytes())
    except (OSError, TypeError, ValueError):
        return None


def _home():
    return Path(os.environ.get("HOME") or Path.home())


def favicon_dbs():
    home = _home()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    gecko = [home / ".mozilla/firefox", home / ".zen", config / "zen", home / ".librewolf"]
    blink = [
        config / x
        for x in (
            "chromium",
            "google-chrome",
            "BraveSoftware/Brave-Browser",
            "microsoft-edge",
            "vivaldi",
        )
    ]
    out = []
    seen = set()
    for base in gecko:
        for p in sorted(base.glob("*/favicons.sqlite")):
            rp = str(p)
            if rp not in seen:
                seen.add(rp)
                out.append(("gecko", p))
    for base in blink:
        for p in sorted(base.glob("*/Favicons")):
            rp = str(p)
            if rp not in seen:
                seen.add(rp)
                out.append(("blink", p))
    return out


GECKO = (
    "SELECT data FROM moz_icons WHERE data IS NOT NULL AND (icon_url LIKE ? ESCAPE '\\'"
    " OR icon_url LIKE ? ESCAPE '\\') ORDER BY ABS(width - 64) LIMIT 1"
)
BLINK = (
    "SELECT b.image_data FROM favicons f JOIN favicon_bitmaps b ON b.icon_id = f.id"
    " WHERE b.image_data IS NOT NULL AND (f.url LIKE ? ESCAPE '\\' OR f.url LIKE ? ESCAPE '\\')"
    " ORDER BY ABS(b.width - 64) LIMIT 1"
)


def site_icon(host, dbs=None):
    host = host.lower().removeprefix("www.")
    if not HOST.fullmatch(host):
        return None
    safe = host.replace("\\", "").replace("%", "\\%").replace("_", "\\_")
    patterns = (f"https://{safe}/%", f"https://www.{safe}/%")
    for kind, path in favicon_dbs() if dbs is None else dbs:
        try:
            # immutable=1 : aucune prise de verrou ni fichier annexe créé dans le profil.
            db = sqlite3.connect(
                f"file:{quote(str(path))}?mode=ro&immutable=1", uri=True, timeout=0.2
            )
        except sqlite3.Error:
            continue
        try:
            row = db.execute(GECKO if kind == "gecko" else BLINK, patterns).fetchone()
        except sqlite3.Error:
            row = None
        finally:
            db.close()
        if row and (found := data_uri(row[0])):
            return found
    return None


def app_icon(name, size=48):
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gio, Gtk
    except (ImportError, ValueError):
        return None
    key = name.lower()
    short = key.rsplit(".", 1)[-1]
    info = None
    for cand in dict.fromkeys((name, key, short)):
        try:
            info = Gio.DesktopAppInfo.new(cand + ".desktop")
        except TypeError:
            info = None
        if info:
            break
    if not info:
        global _desktop_index
        if _desktop_index is None:
            _desktop_index = []
            for a in Gio.AppInfo.get_all():
                if not isinstance(a, Gio.DesktopAppInfo):
                    continue
                stem = (a.get_id() or "").lower().removesuffix(".desktop")
                wm = (a.get_startup_wm_class() or "").lower()
                exe = os.path.basename(a.get_executable() or "").lower()
                _desktop_index.append((stem, wm, exe, a))
        for stem, wm, exe, a in _desktop_index:
            if key in (wm, stem, exe) or stem.endswith("." + key):
                info = a
                break
    icon = info.get_icon() if info else None
    if isinstance(icon, Gio.FileIcon):
        return read(icon.get_file().get_path())
    names = list(icon.get_names()) if isinstance(icon, Gio.ThemedIcon) else []
    names += [key, short]
    theme = Gtk.IconTheme.get_default()
    found = theme.choose_icon(list(dict.fromkeys(names)), size, 0) if theme else None
    return read(found.get_filename()) if found else None


def lookup_sites(names):
    """Résout uniquement les favicons de sites (sûr hors du fil GTK)."""
    out = {}
    dbs = None
    for name in list(names)[:MAX_ITEMS] if isinstance(names, list) else []:
        if not isinstance(name, str) or not APP.fullmatch(name):
            continue
        key = "site:" + name
        if key not in _cache:
            dbs = favicon_dbs() if dbs is None else dbs
            _cache[key] = site_icon(name, dbs)
            if len(_cache) > 300:
                _cache.pop(next(iter(_cache)))
        out[key] = _cache[key]
    return out


def lookup_apps(names):
    """Résout uniquement les icônes d'applications (fil principal GTK)."""
    out = {}
    for name in list(names)[:MAX_ITEMS] if isinstance(names, list) else []:
        if not isinstance(name, str) or not APP.fullmatch(name):
            continue
        key = "app:" + name
        if key not in _cache:
            _cache[key] = app_icon(name)
            if len(_cache) > 300:
                _cache.pop(next(iter(_cache)))
        out[key] = _cache[key]
    return out


def lookup(items):
    """items : [[kind, name], ...]. Renvoie {"kind:name": data URI ou None}."""
    out = {}
    apps = []
    sites = []
    for item in list(items)[:MAX_ITEMS] if isinstance(items, list) else []:
        if not (isinstance(item, list) and len(item) == 2 and all(isinstance(x, str) for x in item)):
            continue
        kind, name = item
        if kind == "app":
            apps.append(name)
        elif kind == "site":
            sites.append(name)
    out.update(lookup_apps(apps))
    out.update(lookup_sites(sites))
    return out

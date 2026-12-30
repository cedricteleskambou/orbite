#!/usr/bin/python3 -I
"""Prépare le module de navigateur pour une installation imposée par le système.

Le paquet est signé avec une clé créée une seule fois sur cet ordinateur et jamais partagée.
Usage : module.py DOSSIER_DU_MODULE DOSSIER_DE_SORTIE CLÉ PONT RACINE_ETC
"""

import base64
import hashlib
import io
import json
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HOST = "io.orbite.bridge"
# Dossier de réglages système par famille de navigateur. Ardia lit celui de Chromium.
FAMILIES = ("chromium", "opt/chrome", "brave", "opt/edge", "opt/vivaldi")
GECKO_ID = "orbite@local.invalid"
ZEN = Path("/opt/zen-browser-bin")


def openssl(*args, data=None):
    return subprocess.run(
        ["openssl", *args], input=data, capture_output=True, check=True
    ).stdout


def field(number, data):
    """Champ binaire au format attendu dans l'en-tête du paquet."""

    def varint(n):
        out = b""
        while n > 127:
            out += bytes([n & 127 | 128])
            n >>= 7
        return out + bytes([n])

    return varint(number << 3 | 2) + varint(len(data)) + data


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.chmod(0o644)
    tmp.replace(path)


def pack(source, version, public, key):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(source.iterdir()):
            data = path.read_bytes()
            if path.name == "manifest.json":
                manifest = json.loads(data)
                manifest.update(version=version, key=base64.b64encode(public).decode())
                data = json.dumps(manifest, ensure_ascii=False).encode()
            z.writestr(path.name, data)
    body = buf.getvalue()
    signed = field(1, hashlib.sha256(public).digest()[:16])
    proof = b"CRX3 SignedData\0" + struct.pack("<I", len(signed)) + signed + body
    signature = openssl("dgst", "-sha256", "-sign", str(key), data=proof)
    header = field(2, field(1, public) + field(2, signature)) + field(10000, signed)
    return b"Cr24" + struct.pack("<II", 3, len(header)) + header + body


def zen(source, out, etc, app=ZEN):
    """Zen accepte un module non signé, contrairement à Firefox."""
    if not app.is_dir():
        return
    files = {p.name: p.read_bytes() for p in sorted(source.iterdir())}
    digest = hashlib.sha256(b"".join(n.encode() + b"\0" + d for n, d in files.items())).hexdigest()
    manifest = json.loads(files["manifest.json"])
    # Un nouveau contenu change le nom du paquet : Zen le remplace alors de lui-même.
    package = out / f"orbite-{digest[:12]}.xpi"
    if not package.exists():
        now = int(time.time())
        manifest["version"] = f"1.1.{now // 86400}.{now % 86400 // 2}"
        files["manifest.json"] = json.dumps(manifest, ensure_ascii=False).encode()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)
        for old in out.glob("orbite-*.xpi"):
            old.unlink()
        write(package, buf.getvalue())
    # Le fichier système remplace celui de Zen : ses réglages sont repris d'abord.
    target = etc / "zen/policies/policies.json"
    try:
        policies = json.loads((app / "distribution/policies.json").read_text())["policies"]
    except (OSError, ValueError, KeyError):
        policies = {}
    try:
        policies.update(json.loads(target.read_text())["policies"])
    except (OSError, ValueError, KeyError):
        pass
    policies.setdefault("ExtensionSettings", {})[GECKO_ID] = {
        "installation_mode": "force_installed",
        "install_url": f"file://{package}",
    }
    policies.setdefault("Preferences", {})["xpinstall.signatures.required"] = {
        "Value": False,
        "Status": "locked",
    }
    write(target, json.dumps({"policies": policies}, indent=2).encode())


def main(source, out, key, bridge, etc):
    source, out, key, etc = Path(source), Path(out), Path(key), Path(etc)
    if not key.exists():
        key.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        key.touch(0o600)
        openssl("genrsa", "-out", str(key), "2048")
        key.chmod(0o600)
    public = openssl("rsa", "-in", str(key), "-pubout", "-outform", "DER")
    ident = "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(public).hexdigest()[:32])
    digest = hashlib.sha256()
    for path in sorted(source.iterdir()):
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    mark, crx = out / "empreinte", out / "orbite.crx"
    if not crx.exists() or not mark.exists() or mark.read_text() != digest.hexdigest():
        # Les navigateurs ne remplacent un module que par une version plus haute.
        now = int(time.time())
        version = f"1.1.{now // 86400}.{now % 86400 // 2}"
        write(crx, pack(source, version, public, key))
        write(
            out / "updates.xml",
            "<?xml version='1.0' encoding='UTF-8'?>\n"
            "<gupdate xmlns='http://www.google.com/update2/response' protocol='2.0'>\n"
            f"  <app appid='{ident}'><updatecheck codebase='file://{crx}' version='{version}' />"
            "</app>\n</gupdate>\n".encode(),
        )
        write(mark, digest.hexdigest().encode())
    write(out / "identifiant", ident.encode())
    policy = {"ExtensionInstallForcelist": [f"{ident};file://{out}/updates.xml"]}
    host = {
        "name": HOST,
        "description": "Pont local Orbite",
        "path": bridge,
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{ident}/"],
    }
    for family in FAMILIES:
        base = etc / family
        write(base / "policies/managed/orbite.json", json.dumps(policy, indent=2).encode())
        write(base / f"native-messaging-hosts/{HOST}.json", json.dumps(host, indent=2).encode())
    zen(source.parent / "firefox", out, etc)
    print(ident)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

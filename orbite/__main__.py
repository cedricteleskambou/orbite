import json
import subprocess
import sys
import time

from .desktop import ROOT, setup
from .service import native, request, serve


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "show"
    setup()
    if action == "service":
        return serve()
    if action == "native":
        return native()
    if action in ("focus", "stop", "continue", "pause", "resume"):
        return control(action, sys.argv[2:])
    if action == "status":
        print(json.dumps(request("status"), ensure_ascii=False))
        return
    if action not in ("show", "capture", "smoke"):
        raise SystemExit(
            "orbite [show|capture|service|focus [minutes]|pause|resume|stop|continue|status|smoke]"
        )
    ensure_service(action)
    from .ui import run

    return run(action)


def notify(text):
    try:
        subprocess.run(
            ["notify-send", "-a", "Orbite", "Orbite", text],
            timeout=3,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def control(action, args):
    """Commandes de la barre et du terminal ; le résultat est toujours annoncé."""
    ensure_service(action)
    try:
        if action == "focus":
            minutes = int(args[0]) if args else 25
            request(
                "quickStart",
                dict(presetId="preset-nosocial", title="Minuteur", minutes=minutes, quick=True),
            )
            text = f"Focus de {minutes} min : réseaux sociaux bloqués."
        elif action == "stop":
            left = max(0, round((request("stop", {"reason": "Arrêt anticipé"}) - time.time()) / 60))
            text = f"Arrêt demandé : le blocage sera levé dans {left} min au plus."
        elif action == "continue":
            request("keepGoing")
            text = "Arrêt annulé, la session continue."
        else:
            request(action)
            text = "Pause : le blocage reste actif." if action == "pause" else "Session reprise."
    except (ValueError, OSError) as ex:
        notify(str(ex))
        raise SystemExit(f"orbite : {ex}")
    notify(text)
    print(text)


def ensure_service(action):
    try:
        request("status")
    except OSError:
        # Smoke runs against an isolated test service only; never start the real one.
        if action == "smoke":
            raise SystemExit("smoke : service de test introuvable.")
        if subprocess.run(
            ["systemctl", "--user", "start", "orbite.service"], stderr=subprocess.DEVNULL
        ).returncode:
            subprocess.Popen(
                [str(ROOT / "bin/orbite"), "service"],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        for _ in range(60):
            try:
                request("status")
                break
            except OSError:
                time.sleep(0.08)


if __name__ == "__main__":
    sys.exit(main())

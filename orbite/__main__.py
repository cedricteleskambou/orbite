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
    if action == "stop":
        return request("stop", {"reason": "Sortie de secours"})
    if action == "status":
        print(json.dumps(request("status"), ensure_ascii=False))
        return
    if action not in ("show", "capture", "smoke"):
        raise SystemExit("orbite [show|capture|service|stop|status|smoke]")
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
    from .ui import run

    return run(action)


if __name__ == "__main__":
    sys.exit(main())

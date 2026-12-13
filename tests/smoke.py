"""Start an isolated daemon and open the real GTK/WebKit view until JS is ready."""

import os
import subprocess
import tempfile
import time
from pathlib import Path

cli = Path(__file__).resolve().parents[1] / "bin" / "orbite"
with tempfile.TemporaryDirectory(prefix="orbite-test-") as tmp:
    env = os.environ.copy()
    if env.get("WAYLAND_DISPLAY"):
        env["WAYLAND_DISPLAY"] = str(Path(env["XDG_RUNTIME_DIR"]) / env["WAYLAND_DISPLAY"])
    env.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
    for var in [
        "HOME",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_RUNTIME_DIR",
    ]:
        path = Path(tmp) / var
        path.mkdir(mode=0o700)
        env[var] = str(path)
    env.update(WEBKIT_DISABLE_DMABUF_RENDERER="1", NO_AT_BRIDGE="1")
    daemon = subprocess.Popen([cli, "service"], cwd=tmp, env=env)
    try:
        for _ in range(100):
            if (Path(env["XDG_RUNTIME_DIR"]) / "orbite/control").is_socket():
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("No private socket")
        subprocess.run([cli, "smoke"], env=env, cwd=tmp, check=True, timeout=25)
    finally:
        daemon.terminate()
        daemon.wait(timeout=6)

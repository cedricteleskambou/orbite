import json
from concurrent.futures import Future, ThreadPoolExecutor

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2

from . import icons
from .assistant import propose
from .core import PROFILES
from .desktop import ROOT
from .service import request


def execute(a, p):
    if a == "suggest":
        state = request("state")
        if p.get("project") and p["project"] in state["profiles"]:
            return dict(source="Profil du projet", resources=state["profiles"][p["project"]])
        # Open apps only feed local rules; the optional local model receives generic PROFILES entries.
        return propose(
            p["title"],
            request("apps"),
            state["settings"]["model"],
            [r for _, rows in PROFILES for r in rows],
        )
    if a == "extensions":
        Gio.AppInfo.launch_default_for_uri((ROOT / "extensions").as_uri(), None)
        return True
    return request(a, p)


def run(mode):
    GLib.set_prgname("orbite")
    GLib.set_application_name("Orbite")
    capture = mode == "capture"
    smoke = mode == "smoke"
    app = Gtk.Application(
        application_id="io.github.orbite."
        + ("Capture" if capture else "Smoke" if smoke else "Desktop"),
        flags=Gio.ApplicationFlags.FLAGS_NONE,
    )
    pool = ThreadPoolExecutor(3)
    ok = False

    def activate(app):
        if app.get_windows():
            app.get_windows()[0].present()
            return
        window = Gtk.ApplicationWindow(application=app, title="Orbite")
        window.set_default_size(*((520, 220) if capture else (1110, 660)))
        try:
            window.set_icon_from_file(str(ROOT / "web/orbite.svg"))
        except GLib.Error as ex:
            # Sans chargeur SVG gdk-pixbuf (librsvg absent), l'icône reste celle du thème.
            if ex.domain != "gdk-pixbuf-error-quark":
                raise
            window.set_icon_name("orbite")
        manager = WebKit2.UserContentManager()
        view = WebKit2.WebView.new_with_user_content_manager(manager)
        view.get_settings().set_enable_write_console_messages_to_stdout(smoke)
        view.set_background_color(window.get_style_context().get_color(Gtk.StateFlags.NORMAL))
        uri = (ROOT / "web/index.html").as_uri()

        def policy(view, decision, kind):
            if kind in (
                WebKit2.PolicyDecisionType.NAVIGATION_ACTION,
                WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION,
            ):
                dest = decision.get_navigation_action().get_request().get_uri()
                if dest.split("#")[0] != uri:
                    decision.ignore()
                    return True
            return False

        view.connect("decide-policy", policy)

        def reply(n, f):
            try:
                result = [n, f.result(), None]
            except Exception as ex:
                result = [n, None, str(ex)]
            js = "receive(..." + json.dumps(result) + ")"
            if window.get_visible():
                view.evaluate_javascript(js, -1, None, None, None, None, None)
            return False

        def message(_, msg):
            nonlocal ok
            if not view.get_uri() or view.get_uri().split("#")[0] != uri:
                return
            n, a, p = json.loads(msg.get_js_value().to_string())
            if a == "ready" and smoke:
                ok = True
                app.quit()
                return
            if a == "close" and capture:
                app.quit()
                return
            if a == "icons":
                # Thème d'icônes GTK : appel sur le fil principal, résultats mis en cache.
                done = Future()
                try:
                    done.set_result(icons.lookup(p.get("items", [])))
                except Exception as ex:
                    done.set_exception(ex)
                GLib.idle_add(reply, n, done)
                return
            pool.submit(execute, a, p).add_done_callback(lambda f: GLib.idle_add(reply, n, f))

        manager.connect("script-message-received::orbite", message)
        manager.register_script_message_handler("orbite")
        window.add(view)

        def closing(*_):
            if not capture:
                try:
                    if (request("status").get("session") or {}).get("status") in (
                        "running",
                        "paused",
                    ):
                        window.iconify()
                        return True
                except OSError:
                    pass
            return False

        window.connect("delete-event", closing)
        window.show_all()
        view.load_uri(uri + "#" + mode)
        if smoke:
            GLib.timeout_add_seconds(12, app.quit)

    app.connect("activate", activate)
    app.run([])
    pool.shutdown(wait=False)
    if smoke:
        print("WebKit:", "OK" if ok else "FAIL")
        return 0 if ok else 1

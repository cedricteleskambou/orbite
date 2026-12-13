import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

BarWidget {
    id: root
    moduleName: "orbite.focus"
    implicitWidth: button.implicitWidth
    implicitHeight: button.implicitHeight

    // Lecture seule de l'état publié par le service ; absent = widget neutre.
    property string title: ""
    property real until: 0
    property real left: 0
    property bool paused: false
    property real now: Date.now() / 1000

    readonly property string statusPath:
        (Quickshell.env("XDG_RUNTIME_DIR") || "/tmp") + "/orbite/status.json"

    function formatSecs(s) {
        var secs = Math.max(0, Math.round(s))
        var m = Math.floor(secs / 60)
        var r = secs % 60
        return m + ":" + (r < 10 ? "0" : "") + r
    }

    function remaining() {
        if (paused) return left > 0 ? formatSecs(left) : ""
        if (until <= 0) return ""
        return formatSecs(until - now)
    }

    function label() {
        if (!title) return "Orbite"
        var t = title.length > 24 ? title.slice(0, 23) + "…" : title
        var rem = remaining()
        if (paused) return rem ? "⏸ " + t + " · " + rem : "⏸ " + t
        return rem ? t + " · " + rem : t
    }

    Translations {
        id: strings
        directory: Qt.resolvedUrl("i18n")
    }

    FileView {
        id: status
        path: root.statusPath
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: {
            try {
                var d = JSON.parse(text())
                root.title = d.title || ""
                root.until = Number(d.until) || 0
                root.left = Number(d.left) || 0
                root.paused = !!d.paused
                root.now = Date.now() / 1000
            } catch (e) {
                root.title = ""
                root.until = 0
                root.left = 0
                root.paused = false
            }
        }
        onLoadFailed: {
            root.title = ""
            root.until = 0
            root.left = 0
            root.paused = false
        }
    }

    Timer {
        interval: 1000
        running: root.until > 0 && !root.paused
        repeat: true
        onTriggered: root.now = Date.now() / 1000
    }

    WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: root.label()
        tooltipText: root.title
            ? (root.paused ? strings.t("En pause : %1") : strings.t("En cours : %1")).arg(root.title)
            : strings.t("Orbite · aucune tâche en cours")
        onPressed: function (mouseButton) {
            if (!root.bar) return
            if (mouseButton === Qt.RightButton) root.bar.run("orbite capture")
            else root.bar.run("orbite")
        }
    }
}

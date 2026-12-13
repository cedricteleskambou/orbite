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
    property bool paused: false
    property real now: Date.now() / 1000

    readonly property string statusPath:
        (Quickshell.env("XDG_RUNTIME_DIR") || "/tmp") + "/orbite/status.json"

    function remaining() {
        if (until <= 0) return ""
        var s = Math.max(0, Math.round(until - now))
        var m = Math.floor(s / 60)
        var r = s % 60
        return m + ":" + (r < 10 ? "0" : "") + r
    }

    function label() {
        if (!title) return "Orbite"
        var t = title.length > 24 ? title.slice(0, 23) + "…" : title
        var left = remaining()
        if (paused) return "⏸ " + t
        return left ? t + " · " + left : t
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
                root.paused = !!d.paused
            } catch (e) {
                root.title = ""
                root.until = 0
                root.paused = false
            }
        }
        onLoadFailed: {
            root.title = ""
            root.until = 0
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
            : strings.t("Orbite · aucune tâche en cours").arg(root.title)
        onPressed: function (mouseButton) { root.bar.run("orbite") }
    }
}

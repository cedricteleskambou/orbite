import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
    id: root
    moduleName: "orbite.focus"
    implicitWidth: button.implicitWidth
    implicitHeight: button.implicitHeight

    // Session synchronisée depuis le service Orbite (lecture seule).
    property string sessionTitle: ""
    property real sessionUntil: 0
    property real sessionLeft: 0
    property real sessionTotal: 0
    property bool sessionPaused: false
    property real sessionStopAt: 0

    // Minuteur autonome « cube » (1 clic depuis la barre si aucune session Orbite).
    property string quickTitle: ""
    property real quickUntil: 0
    property real quickLeft: 0
    property real quickTotal: 0
    property bool quickPaused: false

    property real now: Date.now() / 1000
    property bool popupOpen: false

    // État du palier grand format (OverlayWindow sans vol de focus).
    property bool milestoneOpen: false
    property string milestoneTag: ""
    property string milestoneDigits: ""
    property string milestoneSub: ""
    property real milestoneProgress: 0
    property bool milestoneLiveTick: true
    property int prevRemaining: -1
    property int lastMilestoneKey: -1
    property string lastRunId: ""

    readonly property int milestoneStep: Math.max(60, Math.round(Number(root.setting("milestoneMinutes", 15)) * 60))
    readonly property string statusPath:
        (Quickshell.env("XDG_RUNTIME_DIR") || "/tmp") + "/orbite/status.json"

    readonly property bool hasSessionTimer: sessionUntil > 0 || (sessionPaused && sessionLeft > 0)
    readonly property bool hasQuickTimer: !hasSessionTimer && (quickUntil > 0 || (quickPaused && quickLeft > 0))
    readonly property bool hasTimer: hasSessionTimer || hasQuickTimer
    readonly property bool isPaused: hasSessionTimer ? sessionPaused : (hasQuickTimer ? quickPaused : false)
    readonly property bool timerRunning: hasTimer && !isPaused

    readonly property string activeTitle: hasSessionTimer ? sessionTitle : (hasQuickTimer ? quickTitle : sessionTitle)
    readonly property real activeUntil: hasSessionTimer ? sessionUntil : (hasQuickTimer ? quickUntil : 0)
    readonly property real activeLeft: hasSessionTimer ? sessionLeft : (hasQuickTimer ? quickLeft : 0)
    readonly property real activeTotal: hasSessionTimer ? sessionTotal : (hasQuickTimer ? quickTotal : 0)

    readonly property int remainingSecs: {
        if (!hasTimer) return 0
        if (isPaused) return Math.max(0, Math.round(activeLeft))
        return Math.max(0, Math.ceil(activeUntil - now))
    }

    readonly property real progressRatio: {
        if (!hasTimer || activeTotal <= 0) return 0
        return Math.max(0, Math.min(1, remainingSecs / activeTotal))
    }

    readonly property bool urgentPhase: timerRunning && remainingSecs > 0 && remainingSecs <= 300

    function close() {
        popupOpen = false
    }

    function isFocusedOutput() {
        var focused = Hyprland.focusedMonitor
        if (!root.bar || !root.bar.screen || !focused) return true
        return root.bar.screen.name === focused.name
    }

    function formatClock(secs) {
        var s = Math.max(0, Math.round(secs))
        var m = Math.floor(s / 60)
        var r = s % 60
        return (m < 10 ? "0" : "") + m + ":" + (r < 10 ? "0" : "") + r
    }

    function sanitize(text) {
        return String(text || "").replace(/[<>]/g, "")
    }

    function barLabel() {
        if (hasTimer) {
            var clock = formatClock(remainingSecs)
            return isPaused ? "󰏤 " + clock : "󰔛 " + clock
        }
        if (sessionTitle) {
            var t = sessionTitle.length > 16 ? sessionTitle.slice(0, 15) + "…" : sessionTitle
            return "󰔛 " + t
        }
        return "󰔛 Orbite"
    }

    function barTooltip() {
        var name = sanitize(activeTitle)
        if (hasTimer) {
            var clock = formatClock(remainingSecs)
            var base = name ? (name + " · " + clock) : clock
            return (isPaused ? strings.t("En pause : %1") : strings.t("En cours : %1")).arg(base)
        }
        if (name) return strings.t("En cours : %1").arg(name)
        return strings.t("Clic gauche : minuteur · Clic droit : capture")
    }

    function triggerMilestone(tag, digits, sub, durationMs, liveTick) {
        if (!isFocusedOutput()) return
        milestoneTag = tag
        milestoneDigits = digits
        milestoneSub = sub
        milestoneProgress = progressRatio
        milestoneLiveTick = liveTick
        milestoneOpen = true
        milestoneHideTimer.interval = durationMs
        milestoneHideTimer.restart()
    }

    // Le minuteur est une vraie session Orbite : il bloque les réseaux sociaux.
    function startQuick(mins) {
        popupOpen = false
        if (root.bar) root.bar.run("orbite focus " + mins)
    }

    function sessionCommand(name) {
        popupOpen = false
        if (root.bar) root.bar.run("orbite " + name)
    }

    function stopLabel() {
        if (sessionStopAt <= 0) return strings.t("Arrêter (10 min)")
        return strings.t("Annuler l’arrêt")
    }

    function toggleQuickPause() {
        if (!hasQuickTimer) return
        now = Date.now() / 1000
        if (quickPaused) {
            quickUntil = now + quickLeft
            quickLeft = 0
            quickPaused = false
        } else {
            quickLeft = Math.max(0, Math.ceil(quickUntil - now))
            quickUntil = 0
            quickPaused = true
        }
        popupOpen = false
    }

    function stopQuick() {
        quickUntil = 0
        quickLeft = 0
        quickTotal = 0
        quickPaused = false
        quickTitle = ""
        prevRemaining = -1
        lastMilestoneKey = -1
        milestoneOpen = false
        popupOpen = false
    }

    function checkMilestones() {
        if (!timerRunning) return
        var rem = remainingSecs
        if (milestoneOpen && milestoneLiveTick) {
            milestoneDigits = formatClock(rem)
            milestoneProgress = progressRatio
        }
        if (prevRemaining < 0) {
            prevRemaining = rem
            return
        }
        if (rem === 0 && prevRemaining > 0) {
            if (lastMilestoneKey !== 0) {
                lastMilestoneKey = 0
                triggerMilestone(strings.t("Temps écoulé"), "00:00", activeTitle, 5000, false)
            }
            if (hasQuickTimer) {
                quickUntil = 0
                quickLeft = 0
                quickPaused = false
            }
            prevRemaining = 0
            return
        }
        if (rem > 0 && prevRemaining > rem) {
            var step = milestoneStep
            var prevBucket = Math.floor((prevRemaining - 1) / step)
            var curBucket = Math.floor((rem - 1) / step)
            if (curBucket < prevBucket) {
                var hitSecs = (curBucket + 1) * step
                if (hitSecs > 0 && hitSecs < activeTotal && lastMilestoneKey !== hitSecs) {
                    lastMilestoneKey = hitSecs
                    var minsLeft = Math.round(hitSecs / 60)
                    triggerMilestone(
                        strings.t("Palier · %1 min restantes").arg(Commons.I18n.formatNumber(minsLeft)),
                        formatClock(rem),
                        activeTitle,
                        4200,
                        true
                    )
                }
            } else if (activeTotal >= 600 && prevRemaining > 300 && rem <= 300 && lastMilestoneKey !== 300) {
                lastMilestoneKey = 300
                triggerMilestone(
                    strings.t("Sprint final · 5 min"),
                    formatClock(rem),
                    activeTitle,
                    3800,
                    true
                )
            }
        }
        prevRemaining = rem
    }

    Translations {
        id: strings
        directory: Qt.resolvedUrl("i18n")
    }

    FileView {
        id: statusFile
        path: root.statusPath
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: {
            try {
                var d = JSON.parse(text())
                var nextTitle = String(d.title || "")
                var nextUntil = Number(d.until) || 0
                var nextLeft = Number(d.left) || 0
                var nextTotal = Number(d.total) || 0
                var nextPaused = !!d.paused
                var runId = nextUntil > 0 ? (nextTitle + ":" + Math.round(nextUntil)) : ""
                var startedFresh = nextUntil > 0 && !nextPaused && runId !== root.lastRunId

                root.sessionTitle = nextTitle
                root.sessionUntil = nextUntil
                root.sessionLeft = nextLeft
                root.sessionTotal = nextTotal
                root.sessionPaused = nextPaused
                root.sessionStopAt = Number(d.stopAt) || 0
                root.now = Date.now() / 1000

                if (startedFresh) {
                    root.lastRunId = runId
                    root.prevRemaining = Math.max(0, Math.ceil(nextUntil - root.now))
                    root.lastMilestoneKey = -1
                    root.triggerMilestone(
                        strings.t("Session lancée"),
                        root.formatClock(root.prevRemaining),
                        nextTitle,
                        2600,
                        true
                    )
                } else if (nextUntil <= 0 && !nextPaused) {
                    root.lastRunId = ""
                    if (!root.hasQuickTimer) {
                        root.prevRemaining = -1
                        root.lastMilestoneKey = -1
                    }
                }
            } catch (e) {
                root.sessionTitle = ""
                root.sessionUntil = 0
                root.sessionLeft = 0
                root.sessionTotal = 0
                root.sessionPaused = false
                root.sessionStopAt = 0
            }
        }
        onLoadFailed: {
            root.sessionTitle = ""
            root.sessionUntil = 0
            root.sessionLeft = 0
            root.sessionTotal = 0
            root.sessionPaused = false
            root.sessionStopAt = 0
        }
    }

    Timer {
        id: ticker
        interval: 1000
        running: root.timerRunning
        repeat: true
        onTriggered: {
            root.now = Date.now() / 1000
            root.checkMilestones()
        }
    }

    Timer {
        id: milestoneHideTimer
        interval: 4200
        repeat: false
        onTriggered: root.milestoneOpen = false
    }

    WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: root.barLabel()
        active: root.urgentPhase
        tooltipText: root.barTooltip()
        onPressed: function (mouseButton) {
            if (mouseButton === Qt.RightButton) {
                if (root.bar) root.bar.run("orbite capture")
            } else {
                root.popupOpen = !root.popupOpen
            }
        }

        // Jauge fine de progression en bas du bouton (marqueur visuel continu).
        Rectangle {
            visible: root.hasTimer && root.activeTotal > 0
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.leftMargin: Style.space(6)
            anchors.rightMargin: Style.space(6)
            height: Math.max(2, Style.space(2))
            radius: 1
            color: Util.alpha(Commons.Color.popups.text, 0.22)

            Rectangle {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: Math.round(parent.width * root.progressRatio)
                radius: 1
                color: root.urgentPhase ? Commons.Color.urgent : Commons.Color.accent

                Behavior on width {
                    NumberAnimation { duration: Style.duration(250); easing.type: Easing.OutCubic }
                }
            }
        }
    }

    // Carte rapide (façon cube minuteur 1 clic) au clic gauche sur le widget.
    PopupCard {
        id: popup
        anchorItem: root
        bar: root.bar
        owner: root
        open: root.popupOpen
        contentWidth: popup.fittedContentWidth(Style.space(276))
        contentHeight: popup.fittedContentHeight(popupColumn.implicitHeight)

        Column {
            id: popupColumn
            width: parent.width
            spacing: Style.space(10)

            Row {
                width: parent.width
                spacing: Style.space(8)
                Text {
                    textFormat: Text.PlainText
                    text: root.hasTimer ? root.formatClock(root.remainingSecs) : strings.t("Minuteur rapide")
                    color: Commons.Color.popups.text
                    font.family: Style.font.family
                    font.pixelSize: root.hasTimer ? Style.font.title : Style.font.subtitle
                    font.bold: true
                }
            }

            Text {
                visible: root.activeTitle !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.activeTitle
                color: Util.alpha(Commons.Color.popups.text, 0.72)
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
                elide: Text.ElideRight
                maximumLineCount: 1
            }

            // Boutons durées « cube » (visibles hors session Orbite).
            Row {
                visible: !root.hasSessionTimer
                width: parent.width
                spacing: Style.space(6)

                Repeater {
                    model: [15, 25, 45, 60]
                    Button {
                        required property int modelData
                        width: Math.floor((popupColumn.width - Style.space(18)) / 4)
                        text: modelData + "m"
                        onClicked: root.startQuick(modelData)
                    }
                }
            }

            Text {
                visible: root.sessionStopAt > 0
                width: parent.width
                textFormat: Text.PlainText
                text: strings.t("Arrêt à %1").arg(Qt.formatTime(new Date(root.sessionStopAt * 1000), "HH:mm"))
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
            }

            Row {
                visible: root.hasSessionTimer
                width: parent.width
                spacing: Style.space(6)

                Button {
                    width: Math.floor((popupColumn.width - Style.space(6)) / 2)
                    text: root.sessionPaused ? strings.t("Reprendre") : strings.t("Pause")
                    onClicked: root.sessionCommand(root.sessionPaused ? "resume" : "pause")
                }
                Button {
                    width: Math.floor((popupColumn.width - Style.space(6)) / 2)
                    text: root.stopLabel()
                    onClicked: root.sessionCommand(root.sessionStopAt > 0 ? "continue" : "stop")
                }
            }

            Row {
                visible: root.hasQuickTimer
                width: parent.width
                spacing: Style.space(6)

                Button {
                    width: Math.floor((popupColumn.width - Style.space(6)) / 2)
                    text: root.quickPaused ? strings.t("Reprendre") : strings.t("Pause")
                    onClicked: root.toggleQuickPause()
                }
                Button {
                    width: Math.floor((popupColumn.width - Style.space(6)) / 2)
                    text: strings.t("Arrêter")
                    onClicked: root.stopQuick()
                }
            }

            Row {
                width: parent.width
                spacing: Style.space(6)

                Button {
                    width: Math.floor((popupColumn.width - Style.space(6)) / 2)
                    text: strings.t("Ouvrir Orbite")
                    onClicked: {
                        root.popupOpen = false
                        if (root.bar) root.bar.run("orbite")
                    }
                }
                Button {
                    width: Math.floor((popupColumn.width - Style.space(6)) / 2)
                    text: strings.t("Capture rapide")
                    onClicked: {
                        root.popupOpen = false
                        if (root.bar) root.bar.run("orbite capture")
                    }
                }
            }
        }
    }

    // Surgissement grand format aux paliers : chiffres seuls centrés sans fond (click-through, zéro vol de focus).
    OverlayWindow {
        id: milestoneOverlay
        shown: root.milestoneOpen
        shownKeyboardFocus: WlrKeyboardFocus.None
        WlrLayershell.namespace: "omarchy-orbite-milestone"
        mask: Region {}

        Text {
            id: digitsText
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: root.milestoneDigits
            color: root.urgentPhase ? Commons.Color.urgent : Commons.Color.popups.text
            style: Text.Outline
            styleColor: Util.alpha("#000000", 0.65)
            font.family: Style.font.family
            font.pixelSize: Style.space(116)
            font.bold: true
            font.features: ({ "tnum": 1 })
            opacity: root.milestoneOpen ? 1 : 0
            scale: root.milestoneOpen ? 1 : 0.95

            Behavior on opacity {
                NumberAnimation {
                    duration: Style.duration(root.milestoneOpen ? 220 : 140)
                    easing.type: Easing.OutCubic
                }
            }
            Behavior on scale {
                NumberAnimation {
                    duration: Style.duration(root.milestoneOpen ? 220 : 140)
                    easing.type: Easing.Bezier
                    easing.bezierCurve: Style.easeOut
                }
            }
        }
    }
}

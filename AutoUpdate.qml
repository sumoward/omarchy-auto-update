import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
    // Financial Times look and feel (Brian, 2026-12-17)
    readonly property color ftPaper: "#fff1e5"
    readonly property color ftCard: "#fff7ef"
    readonly property color ftInk: "#33302e"
    readonly property color ftMuted: "#66605c"
    readonly property color ftClaret: "#990f3d"
    readonly property color ftTeal: "#0d7680"
    readonly property color ftRule: "#ccc1b7"
    readonly property string ftSerif: "Georgia"
  moduleName: "sumoward.auto-update"

  readonly property string program: decodeURIComponent(Qt.resolvedUrl("omarchy-auto-update").toString().replace(/^file:\/\//, ""))
  readonly property string statePath: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/omarchy-auto-update/state.json"

  property var statusData: null
  property bool popupOpen: false
  property bool refreshPending: false
  property bool busy: false
  property bool hasError: false

  readonly property bool scheduleEnabled: statusData !== null ? Boolean(statusData.enabled) : true
  readonly property string currentMode: statusData !== null && statusData.mode ? statusData.mode : "notify-only"
  readonly property int pendingCount: statusData !== null && statusData.pending_count !== undefined ? Number(statusData.pending_count) : 0
  readonly property string nextRunText: statusData !== null && statusData.next_run ? statusData.next_run : "Not scheduled"
  readonly property var lastRun: statusData !== null ? statusData.last_run : null
  readonly property bool batteryGuard: statusData !== null && statusData.guards ? Boolean(statusData.guards.battery) : true
  readonly property bool meteredGuard: statusData !== null && statusData.guards ? Boolean(statusData.guards.metered) : true
  readonly property var historyList: statusData !== null && statusData.history ? statusData.history : []

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  function refresh() {
    if (statusProcess.running) {
      refreshPending = true
    } else {
      statusProcess.running = true
    }
  }

  function runCli(args) {
    if (actionProcess.running) return
    busy = true
    actionProcess.command = [root.program].concat(args)
    actionProcess.running = true
  }

  function statusColor(status) {
    if (status === "error") return Commons.Color.urgent
    if (status === "skipped") return Commons.Color.warning
    if (status === "updates_available" || status === "downloaded") return root.ftTeal
    return root.ftTeal
  }

  function shortTimestamp(iso) {
    if (!iso) return "never"
    return String(iso).replace("T", " ").replace("Z", " UTC")
  }

  Component.onCompleted: refresh()

  FileView {
    path: root.statusData === null ? "" : root.statePath
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.refresh()
  }

  Timer {
    interval: 60000
    repeat: true
    running: true
    onTriggered: root.refresh()
  }

  Process {
    id: statusProcess
    command: [root.program, "status", "--json", "--history-limit", "8"]
    stdout: StdioCollector {
      onStreamFinished: {
        if (!text.trim()) return
        try {
          root.statusData = JSON.parse(text)
          root.hasError = false
        } catch (err) {
          root.hasError = true
        }
      }
    }
    onExited: function(exitCode) {
      if (exitCode !== 0) root.hasError = true
      if (root.refreshPending) {
        root.refreshPending = false
        Qt.callLater(root.refresh)
      }
    }
  }

  Process {
    id: actionProcess
    onExited: function(exitCode) {
      root.busy = false
      if (exitCode !== 0) root.hasError = true
      root.refresh()
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: {
      if (root.busy) return "Updating..."
      if (root.hasError && !root.statusData) return "Auto Update"
      if (!root.scheduleEnabled) return "Updates (Paused)"
      if (root.lastRun && root.lastRun.status === "error") return "Update Error"
      if (root.pendingCount > 0) return "Updates (" + root.pendingCount + ")"
      return "Up to date"
    }
    dimmed: !root.scheduleEnabled
    fixedHeight: vertical ? labelWidth + 16 : -1
    textRotation: vertical ? 90 : 0
    tooltipText: root.hasError && !root.statusData
      ? "Auto Update could not run. Try omarchy-auto-update status in a terminal."
      : (root.statusData && root.statusData.tooltip ? root.statusData.tooltip : "Auto Update loading")
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) {
        root.runCli(["toggle", "pause"])
      } else if (mouseButton === Qt.MiddleButton) {
        root.runCli(["run"])
      } else {
        root.popupOpen = !root.popupOpen
        if (root.popupOpen) root.refresh()
      }
    }
  }

  PopupWindow {
    id: popup
    visible: root.popupOpen
    anchor.item: button
    anchor.edges: Edges.Bottom
    anchor.gravity: Edges.Bottom
    implicitWidth: 380
    implicitHeight: panelContent.implicitHeight + 28
    color: "transparent"

    Rectangle {
      anchors.fill: parent
      radius: Commons.Style.cornerRadius
      color: root.ftPaper
      border.width: 1
      border.color: root.ftRule

      ColumnLayout {
        id: panelContent
        anchors.fill: parent
        anchors.margins: 14
        spacing: 10

        RowLayout {
          Layout.fillWidth: true
          spacing: 8

          Text {
            text: "Omarchy Auto Update"
            color: root.ftInk
            font.family: root.ftSerif
            font.pixelSize: Commons.Style.fontBaseSize + 2
            font.bold: true
            Layout.fillWidth: true
          }

          Rectangle {
            radius: 6
            color: root.scheduleEnabled ? root.ftTeal : Commons.Color.warning
            implicitWidth: statusBadgeText.implicitWidth + 14
            implicitHeight: statusBadgeText.implicitHeight + 6

            Text {
              id: statusBadgeText
              anchors.centerIn: parent
              text: root.scheduleEnabled ? "Enabled" : "Paused"
              color: root.ftPaper
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 2
              font.bold: true
            }
          }

          Rectangle {
            radius: 6
            color: root.ftPaper
            border.width: 1
            border.color: root.ftRule
            implicitWidth: modeBadgeText.implicitWidth + 14
            implicitHeight: modeBadgeText.implicitHeight + 6

            Text {
              id: modeBadgeText
              anchors.centerIn: parent
              text: root.currentMode
              color: root.ftTeal
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 2
              font.bold: true
            }
          }
        }

        Rectangle {
          Layout.fillWidth: true
          implicitHeight: summaryGrid.implicitHeight + 16
          radius: Commons.Style.cornerRadius - 2
          color: root.ftPaper

          GridLayout {
            id: summaryGrid
            anchors.fill: parent
            anchors.margins: 8
            columns: 2
            columnSpacing: 12
            rowSpacing: 4

            Text {
              text: "Pending Updates"
              color: root.ftMuted
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }
            Text {
              text: root.pendingCount + " package(s)"
              color: root.pendingCount > 0 ? root.ftTeal : root.ftInk
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
              font.bold: true
              horizontalAlignment: Text.AlignRight
              Layout.fillWidth: true
            }

            Text {
              text: "Last Run"
              color: root.ftMuted
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }
            Text {
              text: root.lastRun ? (root.lastRun.status + " · " + root.shortTimestamp(root.lastRun.timestamp)) : "Never"
              color: root.lastRun ? root.statusColor(root.lastRun.status) : root.ftMuted
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
              elide: Text.ElideRight
              horizontalAlignment: Text.AlignRight
              Layout.fillWidth: true
            }

            Text {
              text: "Next Scheduled"
              color: root.ftMuted
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }
            Text {
              text: root.nextRunText
              color: root.ftInk
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
              elide: Text.ElideRight
              horizontalAlignment: Text.AlignRight
              Layout.fillWidth: true
            }
          }
        }

        GridLayout {
          Layout.fillWidth: true
          columns: 2
          columnSpacing: 8
          rowSpacing: 8

          Rectangle {
            Layout.fillWidth: true
            implicitHeight: 32
            radius: 6
            color: root.ftPaper
            border.width: 1
            border.color: root.scheduleEnabled ? root.ftRule : Commons.Color.warning

            Text {
              anchors.centerIn: parent
              text: root.scheduleEnabled ? "Pause Schedule" : "Resume Schedule"
              color: root.ftInk
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }

            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: root.runCli(["toggle", "pause"])
            }
          }

          Rectangle {
            Layout.fillWidth: true
            implicitHeight: 32
            radius: 6
            color: root.ftPaper
            border.width: 1
            border.color: root.ftRule

            Text {
              anchors.centerIn: parent
              text: root.currentMode === "notify-only" ? "Mode: Notify-only" : (root.currentMode === "download-only" ? "Mode: Download-only" : "Mode: Auto-apply")
              color: root.ftInk
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }

            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: root.runCli(["toggle", "mode"])
            }
          }

          Rectangle {
            Layout.fillWidth: true
            implicitHeight: 32
            radius: 6
            color: root.ftPaper
            border.width: 1
            border.color: root.batteryGuard ? root.ftTeal : root.ftRule

            Text {
              anchors.centerIn: parent
              text: "Battery Guard: " + (root.batteryGuard ? "On" : "Off")
              color: root.ftInk
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }

            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: root.runCli(["toggle", "battery"])
            }
          }

          Rectangle {
            Layout.fillWidth: true
            implicitHeight: 32
            radius: 6
            color: root.ftPaper
            border.width: 1
            border.color: root.meteredGuard ? root.ftTeal : root.ftRule

            Text {
              anchors.centerIn: parent
              text: "Metered Guard: " + (root.meteredGuard ? "On" : "Off")
              color: root.ftInk
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }

            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: root.runCli(["toggle", "metered"])
            }
          }
        }

        RowLayout {
          Layout.fillWidth: true
          spacing: 8

          Rectangle {
            Layout.fillWidth: true
            implicitHeight: 34
            radius: 6
            color: root.busy ? root.ftPaper : root.ftTeal

            Text {
              anchors.centerIn: parent
              text: root.busy ? "Running..." : "Run Now"
              color: root.busy ? root.ftMuted : root.ftPaper
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize
              font.bold: true
            }

            MouseArea {
              anchors.fill: parent
              enabled: !root.busy
              cursorShape: Qt.PointingHandCursor
              onClicked: root.runCli(["run"])
            }
          }

          Rectangle {
            implicitWidth: 86
            implicitHeight: 34
            radius: 6
            color: root.ftPaper
            border.width: 1
            border.color: root.ftRule

            Text {
              anchors.centerIn: parent
              text: "Close"
              color: root.ftInk
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 1
            }

            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: root.popupOpen = false
            }
          }
        }

        Text {
          text: "Recent Runs"
          color: root.ftMuted
          font.family: Commons.Style.fontFamily
          font.pixelSize: Commons.Style.fontBaseSize - 1
          font.bold: true
          Layout.topMargin: 2
        }

        Rectangle {
          Layout.fillWidth: true
          implicitHeight: Math.max(54, Math.min(180, historyColumn.implicitHeight + 12))
          radius: Commons.Style.cornerRadius - 2
          color: root.ftPaper
          clip: true

          ColumnLayout {
            id: historyColumn
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 6
            spacing: 4

            Text {
              visible: root.historyList.length === 0
              text: "No runs recorded yet."
              color: root.ftMuted
              font.family: Commons.Style.fontFamily
              font.pixelSize: Commons.Style.fontBaseSize - 2
            }

            Repeater {
              model: root.historyList.slice(0, 6)

              RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 6

                Rectangle {
                  width: 8
                  height: 8
                  radius: 4
                  color: root.statusColor(modelData.status)
                }

                Text {
                  text: root.shortTimestamp(modelData.timestamp)
                  color: root.ftMuted
                  font.family: Commons.Style.fontFamily
                  font.pixelSize: Commons.Style.fontBaseSize - 2
                }

                Text {
                  text: modelData.message || modelData.status
                  color: root.ftInk
                  font.family: Commons.Style.fontFamily
                  font.pixelSize: Commons.Style.fontBaseSize - 2
                  elide: Text.ElideRight
                  Layout.fillWidth: true
                }
              }
            }
          }
        }
      }
    }
  }
}

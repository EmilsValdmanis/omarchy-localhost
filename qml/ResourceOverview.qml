pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Theme
import qs.Ui
import "Resources.js" as Resources
import "Sources.js" as Sources

BorderSurface {
  id: root
  objectName: "memoryOverview"
  required property bool showCpu
  required property bool showMemory
  required property var cpuStats
  required property var memoryStats
  required property color foreground
  required property bool panelActive
  required property bool compact
  readonly property color dim: Qt.darker(foreground, 1.4)
  readonly property color otherUsageColor: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.32)

  function cpuSegments() {
    if (cpuStats.systemPercent < 0) return []
    var segments = cpuStats.projects.map(function(project) {
      return { fraction: project.barPercent / 100, color: Sources.colorFor(project.key, Theme.Color.accent.hslHue),
        tip: project.label + " · " + Resources.formatMachinePercent(project.percent) + " of system CPU" }
    })
    segments.push({ fraction: cpuStats.otherPercent / 100, color: otherUsageColor,
      tip: "Other apps and system · " + Resources.formatMachinePercent(cpuStats.otherPercent) })
    segments.push({ fraction: cpuStats.idlePercent / 100, color: "transparent",
      tip: "Idle · " + Resources.formatMachinePercent(cpuStats.idlePercent) })
    return segments
  }

  function memorySegments() {
    var total = memoryStats.totalBytes
    if (total <= 0) return []
    var segments = memoryStats.projects.map(function(project) {
      return { fraction: project.barBytes / total, color: Sources.colorFor(project.key, Theme.Color.accent.hslHue),
        tip: project.label + " · " + Resources.formatMemory(project.bytes) }
    })
    segments.push({ fraction: memoryStats.otherBytes / total, color: otherUsageColor,
      tip: "Other apps and system · " + Resources.formatMemory(memoryStats.otherBytes) })
    segments.push({ fraction: memoryStats.availableBytes / total, color: "transparent",
      tip: "Free / available · " + Resources.formatMemory(memoryStats.availableBytes) })
    return segments
  }

  component ResourceLabel: Text {
    textFormat: Text.PlainText
    color: root.dim
    font.family: Style.font.family
    font.pixelSize: Style.font.body
  }

  component ResourceValue: ResourceLabel {
    id: value
    required property string description
    Layout.alignment: Qt.AlignRight
    Layout.minimumWidth: Style.space(72)
    horizontalAlignment: Text.AlignRight
    color: root.foreground
    Accessible.name: description + " " + text
    HoverHandler { id: valueHover }
    PanelToolTip {
      visible: valueHover.hovered
      text: value.description
    }
  }

  readonly property int inset: Style.space(compact ? 4 : 8)
  Layout.preferredHeight: resourceLayout.implicitHeight + 2 * inset
  color: Style.controlFill(false, false, root.foreground, Theme.Color.accent)
  borderSpec: Border.controlSpec("normal", root.foreground, Theme.Color.accent)
  radius: Style.cornerRadius

  GridLayout {
    id: resourceLayout
    anchors.fill: parent
    anchors.margins: root.inset
    columns: 4
    rowSpacing: Style.space(3)
    columnSpacing: Style.space(10)

    RowLayout {
      visible: !root.compact
      Layout.columnSpan: 2
      spacing: Style.space(6)
      InlineIcon {
        label: serversLabel
        text: "\uf233"
        color: root.dim
        paintedSize: Style.space(12)
      }
      ResourceLabel { id: serversLabel; text: "Servers" }
    }
    Item { visible: !root.compact; Layout.fillWidth: true }
    RowLayout {
      visible: !root.compact
      Layout.alignment: Qt.AlignRight
      spacing: Style.space(6)
      InlineIcon {
        label: systemLabel
        text: "\uf108"
        color: root.dim
        paintedSize: Style.space(12)
      }
      ResourceLabel { id: systemLabel; text: "System" }
    }

    ResourceLabel { visible: root.showCpu; text: "CPU" }
    ResourceValue {
      visible: root.showCpu
      objectName: "trackedCpu"
      text: Resources.formatMachinePercent(root.cpuStats.serverPercent)
      description: root.cpuStats.systemPercent >= 0 && root.cpuStats.serverPercent > root.cpuStats.systemPercent
        ? "Server and system CPU samples cover different intervals.\nThe bar fits the projects into the measured system usage."
        : "Server share of total CPU capacity"
    }
    ResourceBar {
      visible: root.showCpu
      objectName: "cpuBar"
      Layout.fillWidth: true
      foreground: root.foreground
      panelActive: root.panelActive
      segments: root.cpuSegments()
    }
    ResourceValue {
      visible: root.showCpu
      objectName: "systemCpu"
      text: Resources.formatMachinePercent(root.cpuStats.systemPercent)
      description: "CPU in use across all cores"
    }

    ResourceLabel { visible: root.showMemory; text: "RAM" }
    ResourceValue {
      visible: root.showMemory
      objectName: "trackedMemory"
      text: root.memoryStats.measured ? Resources.formatMemory(root.memoryStats.serverBytes) : "—"
      description: "Server RAM usage"
    }
    ResourceBar {
      visible: root.showMemory
      objectName: "memoryBar"
      Layout.fillWidth: true
      foreground: root.foreground
      panelActive: root.panelActive
      segments: root.memorySegments()
    }
    ResourceValue {
      visible: root.showMemory
      objectName: "totalMemory"
      text: Resources.formatMemory(root.memoryStats.totalBytes)
      description: "Total system RAM"
    }
  }
}

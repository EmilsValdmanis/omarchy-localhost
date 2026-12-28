pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Theme
import qs.Ui
import "Frameworks.js" as Frameworks
import "Resources.js" as Resources

Item {
  id: row
  required property int index
  required property var server
  required property var preferences
  property bool selected: false
  property bool lastSite: false
  property color foreground: Theme.Color.foreground
  property color memoryColor: Theme.Color.accent
  readonly property int valueWidth: Math.max(Style.space(66), Style.font.caption * 6)
  readonly property color dim: Qt.darker(foreground, 1.4)
  readonly property color guideColor: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.22)
  readonly property int guideThickness: Math.max(1, Style.spacing.hairline)
  readonly property string frameworkIcon: server.siteLink && !server.containerId
    ? "\uf0ac" : Frameworks.frameworkIcon(server.frameworkId)
  readonly property string detail: server.projectPath && server.projectPath !== "." ? server.projectPath : ""

  signal rowSelected()
  signal openRequested()

  implicitHeight: Math.max(Style.font.body + Style.font.caption + Style.space(6), Style.space(28)) + Style.space(14)

  component ResourceLine: RowLayout {
    id: line
    required property bool cpu
    readonly property bool showValue: cpu ? row.preferences.showCpuValue : row.preferences.showMemoryValue
    readonly property bool showChart: cpu ? row.preferences.showCpuChart : row.preferences.showMemoryChart
    readonly property bool shown: showValue || showChart
    visible: shown
    Layout.alignment: Qt.AlignRight
    Layout.rightMargin: !showValue && (row.preferences.showCpuValue || row.preferences.showMemoryValue)
      ? row.valueWidth + spacing : 0
    required property var samples
    required property string value
    required property bool available
    required property string tip
    readonly property var times: Resources.historyTimes(row.server.sampleTimes, samples.length)
    spacing: Style.space(9)

    ResourceSparkline {
      visible: line.showChart
      objectName: line.cpu ? "cpuSparkline" : "memorySparkline"
      Layout.preferredWidth: Style.space(62)
      Layout.preferredHeight: Style.space(14)
      samples: line.samples
      times: line.times
      minimumPeak: line.cpu ? 100 : 0
      lineColor: line.cpu ? row.dim : row.memoryColor
    }
    Text {
      visible: line.showValue
      objectName: line.cpu ? "serverCpu" : "serverMemory"
      Layout.preferredWidth: row.valueWidth
      textFormat: Text.PlainText
      text: line.value
      color: line.available ? row.foreground : row.dim
      font.family: Style.font.family
      font.pixelSize: Style.font.caption
      horizontalAlignment: Text.AlignRight
      elide: Text.ElideRight
    }
    HoverHandler { id: resourceHover }
    PanelToolTip {
      visible: resourceHover.hovered
      text: line.tip + (line.showChart ? Resources.elapsedLabel(line.times) : "")
    }
  }

  CursorSurface {
    id: highlight
    objectName: "serverRowHighlight"
    anchors.fill: parent
    anchors.leftMargin: row.server.siteLink ? Style.space(29) : 0
    foreground: row.foreground
    hasCursor: row.selected
  }

  HoverHandler { cursorShape: Qt.PointingHandCursor }
  TapHandler {
    onTapped: row.rowSelected()
    onDoubleTapped: row.openRequested()
  }

  Rectangle {
    visible: row.server.siteLink
    x: Style.space(19)
    y: -Style.space(2)
    width: row.guideThickness
    height: (row.lastSite ? Math.round(row.height / 2) : row.height) - y
    color: row.guideColor
  }

  Rectangle {
    objectName: "proxySiteConnector"
    visible: row.server.siteLink
    x: Style.space(19) + row.guideThickness
    y: Math.round(row.height / 2)
    width: Math.max(0, highlight.x - x)
    height: row.guideThickness
    color: row.guideColor
  }

  RowLayout {
    anchors.fill: parent
    anchors.leftMargin: Style.space(row.server.siteLink ? 32 : 8)
    anchors.rightMargin: Style.space(6)
    spacing: Style.space(9)

    Item {
      id: frameworkItem
      objectName: "serverFrameworkIcon"
      readonly property bool showDependencies: row.server.source === "docker"
        && (row.server.serviceKey.startsWith("compose:") || row.server.dependencyStates !== "")
      Layout.preferredWidth: Style.space(22)
      Layout.preferredHeight: Style.space(24)
      Accessible.role: Accessible.StaticText
      Accessible.name: showDependencies ? "Docker. " + dependencies.text : row.server.framework
      HoverHandler { id: frameworkHover }
      PanelToolTip {
        visible: frameworkHover.hovered && !frameworkItem.showDependencies
        text: row.server.framework
      }
      ComposeDependencyTooltip {
        id: dependencies
        serviceName: row.server.name.split(" / ").pop()
        visible: frameworkHover.hovered && frameworkItem.showDependencies
        details: row.server.dependencyStates
      }
      PaintedGlyph {
        objectName: "frameworkGlyph"
        anchors.fill: parent
        visible: row.frameworkIcon !== ""
        text: row.frameworkIcon
        color: row.selected ? Theme.Color.accent : row.foreground
        fontFamily: Style.font.family
        fontSize: row.server.frameworkId === "docusaurus" ? Style.font.body : Style.font.heading
        paintedSize: Style.space(row.server.frameworkId === "docusaurus" ? 12 : 16)
      }
      ComposeProblemDot {
        anchors.topMargin: Style.space(2)
        dependencyStates: row.server.dependencyStates
      }
      Text {
        anchors.centerIn: parent
        visible: row.frameworkIcon === ""
        textFormat: Text.PlainText
        text: row.server.framework.charAt(0).toUpperCase()
        color: row.foreground
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }
    }

    ColumnLayout {
      id: labels
      Layout.fillWidth: true
      spacing: Style.space(1)
      RowLayout {
        Layout.fillWidth: true
        spacing: Style.space(5)

        Text {
          id: serverNameLabel
          objectName: "serverName"
          Layout.fillWidth: true
          Layout.maximumWidth: Math.ceil(implicitWidth)
          textFormat: Text.PlainText
          text: row.server.name.replace(/^@[^/]+\//, "")
          color: row.foreground
          font.family: Style.font.family
          font.pixelSize: Style.font.body
          font.bold: true
          elide: Text.ElideRight
        }

        Item {
          objectName: "serverLanIcon"
          visible: row.server.lanAvailable
          Layout.preferredWidth: Style.space(14)
          Layout.preferredHeight: serverNameLabel.implicitHeight
          Accessible.role: Accessible.StaticText
          Accessible.name: "LAN sharing available"

          InlineIcon {
            anchors.fill: parent
            label: serverNameLabel
            text: "\uf1e0"
            color: row.dim
          }
          HoverHandler { id: lanHover }
          PanelToolTip {
            visible: lanHover.hovered
            text: "LAN sharing available" + (row.server.lanUrl ? "\n" + row.server.lanUrl : "")
          }
        }

        Item { Layout.fillWidth: true }
      }
      Text {
        objectName: "serverPath"
        visible: row.server.cwdDeleted || row.detail !== ""
        Layout.fillWidth: true
        textFormat: Text.PlainText
        text: row.server.cwdDeleted ? "Working directory deleted" : row.detail
        color: row.server.cwdDeleted ? Theme.Color.urgent : row.dim
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        elide: Text.ElideMiddle
      }
    }

    ColumnLayout {
      visible: (!row.server.siteLink || !!row.server.containerId)
        && (cpuLine.shown || memoryLine.shown)
      spacing: Style.space(1)

      ResourceLine {
        id: cpuLine
        cpu: true
        samples: row.server.cpuHistory
        value: Resources.formatCpu(row.server.cpuPercent)
        available: row.server.cpuPercent >= 0
        tip: available ? "Recent CPU usage · 100% is one full core" : "Waiting for CPU samples"
      }
      ResourceLine {
        id: memoryLine
        cpu: false
        samples: row.server.memoryHistory
        value: Resources.formatMemory(row.server.memoryBytes)
        available: row.server.memoryBytes >= 0
        tip: !available ? "RAM usage unavailable" : showChart ? "Recent server RAM · last " + samples.length + " samples" : "Server RAM usage"
      }
    }

    Button {
      objectName: "openPort"
      text: ":" + row.server.port
      fontSize: Style.font.caption
      horizontalPadding: Style.space(7)
      verticalPadding: Style.space(4)
      foreground: row.foreground
      enabled: !!row.server.localUrl
      tooltipText: enabled ? "Open " + row.server.localUrl : row.server.hint
      onClicked: row.openRequested()
    }
  }
}

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Theme
import qs.Ui
import "Preferences.js" as Preferences

ColumnLayout {
  id: page
  required property var preferences
  required property string errorMessage
  signal changed(var changes)
  signal dismissed()
  readonly property color foreground: Theme.Color.popups.text
  readonly property color dim: Qt.darker(foreground, 1.4)
  readonly property int cellWidth: Style.space(62)
  readonly property int rowHeight: Math.max(Style.space(31), Style.font.body + Style.space(12))
  readonly property bool modified: Object.keys(Preferences.defaults).some(key => preferences[key] !== Preferences.defaults[key])
  spacing: Style.space(8)

  // Keep the panel's keyboard focus on its key catcher, just like the server list.
  readonly property var controls: [countSwitch, emptySwitch, groupSwitch,
    overview.cpu, overview.memory, values.cpu, values.memory, charts.cpu, charts.memory,
    dockerSwitch, proxySwitch, interval, lanSwitch, firewallSwitch, reset]
  property var cursor: null

  function handleKey(event) {
    var key = event.key
    var backward = key === Qt.Key_Up || key === Qt.Key_K || key === Qt.Key_Backtab
      || (key === Qt.Key_Tab && (event.modifiers & Qt.ShiftModifier))
    var forward = key === Qt.Key_Down || key === Qt.Key_J || key === Qt.Key_Tab
    var left = key === Qt.Key_Left || key === Qt.Key_H
    var right = key === Qt.Key_Right || key === Qt.Key_L
    if (cursor === interval && (left || right)) {
      interval.adjust(left ? -1 : 1)
      return
    }
    if (key === Qt.Key_Return || key === Qt.Key_Enter || key === Qt.Key_Space) {
      if (cursor && cursor.enabled && cursor !== interval && !event.isAutoRepeat) cursor.clicked()
      return
    }
    var items = controls.filter(item => item.enabled)
    var index = items.indexOf(cursor)
    if (key === Qt.Key_Home) index = 0
    else if (key === Qt.Key_End) index = items.length - 1
    else if (forward || right || backward || left) {
      let step = backward || left ? -1 : 1
      if (cursor?.metric && key !== Qt.Key_Tab && key !== Qt.Key_Backtab && !left && !right
          && items[index + step]?.metric) {
        if (items[index + step].metric !== cursor.metric && items[index + 2 * step]?.metric) step *= 2
      }
      index = index < 0 ? (step > 0 ? 0 : items.length - 1) : (index + step + items.length) % items.length
    } else return
    cursor = items[index]
    if (cursor === reset) {
      scrollView.contentY = Math.max(0, scrollView.contentHeight - scrollView.height)
      return
    }
    var y = cursor.mapToItem(content, 0, 0).y
    scrollView.contentY = Math.max(0, Math.min(scrollView.contentHeight - scrollView.height,
      Math.min(y, Math.max(scrollView.contentY, y + cursor.height - scrollView.height))))
  }

  component LabelText: Text {
    textFormat: Text.PlainText
    color: page.foreground
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    elide: Text.ElideRight
  }

  component Heading: LabelText {
    color: Theme.Color.accent
    font.bold: true
    topPadding: Style.space(7)
    bottomPadding: Style.space(3)
  }

  component Setting: Item {
    id: control
    required property string keyName
    required property string label
    property string metric: ""
    readonly property bool checked: page.preferences[keyName]
    signal clicked()
    objectName: keyName
    implicitHeight: page.rowHeight
    implicitWidth: metric ? page.cellWidth : content.width
    opacity: enabled ? 1 : 0.45
    Accessible.role: Accessible.CheckBox
    Accessible.name: metric ? metric + " " + label : label
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onPressAction: clicked()
    onClicked: {
      if (enabled) page.changed({ [keyName]: !checked })
    }
    CursorSurface {
      anchors.fill: parent
      foreground: page.foreground
      hasCursor: page.cursor === control || hover.hovered
    }
    LabelText {
      visible: !control.metric
      anchors.left: parent.left
      anchors.leftMargin: Style.space(8)
      anchors.right: toggle.left
      anchors.rightMargin: Style.space(6)
      anchors.verticalCenter: parent.verticalCenter
      text: control.label
    }
    ToggleSwitch {
      id: toggle
      anchors.verticalCenter: parent.verticalCenter
      anchors.right: parent.right
      anchors.rightMargin: Math.round((page.cellWidth - width) / 2)
      interactive: false
      checked: control.checked
      trackHeight: Style.space(16)
      foreground: page.foreground
    }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: { page.cursor = null; control.clicked() } }
  }

  component MetricRow: RowLayout {
    id: row
    required property string label
    required property string suffix
    property alias cpu: cpuSwitch
    property alias memory: memorySwitch
    spacing: 0
    LabelText {
      Layout.fillWidth: true
      leftPadding: Style.space(8)
      text: row.label
    }
    Setting { id: cpuSwitch; label: row.label; metric: "CPU"; keyName: "showCpu" + row.suffix }
    Setting { id: memorySwitch; label: row.label; metric: "RAM"; keyName: "showMemory" + row.suffix }
  }

  component SmallButton: Button {
    foreground: page.foreground
    fontSize: Style.font.caption
    horizontalPadding: Style.space(8)
    verticalPadding: Style.space(5)
  }

  RowLayout {
    Layout.fillWidth: true
    LabelText {
      Layout.fillWidth: true
      text: "Settings"
      font.pixelSize: Style.font.title
      font.bold: true
    }
    SmallButton {
      objectName: "closeSettings"
      text: "Esc  Back"
      Accessible.name: "Back to Localhost"
      onClicked: page.dismissed()
    }
  }

  Item {
    Layout.fillWidth: true
    Layout.fillHeight: true
    Layout.minimumHeight: 0
    implicitHeight: content.implicitHeight
    Flickable {
      id: scrollView
      objectName: "settingsList"
      anchors.fill: parent
      anchors.rightMargin: scrollBar.visible ? scrollBar.width + Style.space(4) : 0
      clip: true
      contentHeight: content.implicitHeight
      contentWidth: width
      boundsBehavior: Flickable.StopAtBounds
      flickableDirection: Flickable.VerticalFlick
      ScrollBar.vertical: ListScrollBar {
        id: scrollBar
        parent: scrollView.parent
        x: parent.width - width
        height: scrollView.height
      }

      Column {
        id: content
        width: scrollView.width
        Component.onCompleted: forceLayout()
        Heading { text: "Appearance"; topPadding: 0 }
        Setting { id: countSwitch; keyName: "showCountBadge"; label: "Show server count in bar" }
        Setting { id: emptySwitch; keyName: "showWhenEmpty"; label: "Show when no servers are running" }
        Setting { id: groupSwitch; keyName: "groupByProject"; label: "Group by project" }

        RowLayout {
          width: content.width
          spacing: 0
          Heading { text: "Resources"; Layout.fillWidth: true }
          Repeater {
            model: ["CPU", "RAM"]
            Heading {
              required property string modelData
              text: modelData
              color: page.dim
              Layout.preferredWidth: page.cellWidth
              horizontalAlignment: Text.AlignHCenter
              font.pixelSize: Style.font.caption
            }
          }
        }
        MetricRow { id: overview; width: content.width; label: "Overview"; suffix: "Overview" }
        MetricRow { id: values; width: content.width; label: "Per-server values"; suffix: "Value" }
        MetricRow { id: charts; width: content.width; label: "Per-server charts"; suffix: "Chart" }

        Heading { text: "Discovery" }
        Setting { id: dockerSwitch; keyName: "includeDocker"; label: "Include Docker" }
        Setting {
          id: proxySwitch
          keyName: "discoverProxySites"
          label: "Discover proxy sites"
          enabled: dockerSwitch.checked
        }
        RowLayout {
          id: interval
          width: content.width
          height: page.rowHeight
          spacing: Style.space(4)
          function adjust(step) {
            var next = page.preferences.refreshIntervalSec + step
            if (next >= 1 && next <= 30) page.changed({ refreshIntervalSec: next })
          }
          LabelText {
            Layout.fillWidth: true
            leftPadding: Style.space(8)
            text: "Refresh interval"
            color: page.cursor === interval ? Theme.Color.accent : page.foreground
          }
          SmallButton {
            objectName: "decreaseInterval"
            text: "−"
            enabled: page.preferences.refreshIntervalSec > 1
            Accessible.name: "Decrease refresh interval"
            onClicked: interval.adjust(-1)
          }
          LabelText {
            Layout.preferredWidth: Style.space(46)
            horizontalAlignment: Text.AlignHCenter
            text: page.preferences.refreshIntervalSec + " s"
          }
          SmallButton {
            objectName: "increaseInterval"
            text: "+"
            enabled: page.preferences.refreshIntervalSec < 30
            Accessible.name: "Increase refresh interval"
            onClicked: interval.adjust(1)
          }
        }

        Heading { text: "Sharing" }
        Setting { id: lanSwitch; keyName: "enableLanSharing"; label: "Enable LAN sharing" }
        Setting {
          id: firewallSwitch
          keyName: "authorizeFirewallForQr"
          label: "Offer firewall setup for QR sharing"
          enabled: lanSwitch.checked
        }
      }
    }
    ListEdgeFades { anchors.fill: scrollView; view: scrollView }
  }

  RowLayout {
    Layout.fillWidth: true
    LabelText {
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      text: page.errorMessage || (page.cursor === interval ? "← →  Adjust interval"
        : Preferences.needsResources(page.preferences) ? "Changes save automatically" : "Resource sampling is off")
      font.pixelSize: Style.font.caption
      color: page.errorMessage ? Theme.Color.urgent : page.dim
    }
    SmallButton {
      id: reset
      objectName: "resetSettings"
      text: "Reset to defaults"
      enabled: page.modified
      hasCursor: page.cursor === reset
      onClicked: { page.cursor = null; page.changed(Preferences.defaults) }
    }
  }
}

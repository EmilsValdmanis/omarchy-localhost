pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Theme
import qs.Ui

ColumnLayout {
  id: root
  signal dismissed()
  readonly property color foreground: Theme.Color.popups.text
  spacing: Style.space(8)

  function scroll(key) {
    var step = Style.space(32)
    var page = Math.max(step, scrollView.height - step)
    var end = Math.max(0, scrollView.contentHeight - scrollView.height)
    var next = scrollView.contentY
    if (key === Qt.Key_J || key === Qt.Key_Down) next += step
    else if (key === Qt.Key_K || key === Qt.Key_Up) next -= step
    else if (key === Qt.Key_PageDown || key === Qt.Key_Space) next += page
    else if (key === Qt.Key_PageUp) next -= page
    else if (key === Qt.Key_Home) next = 0
    else if (key === Qt.Key_End) next = end
    else return
    scrollView.cancelFlick()
    scrollView.contentY = Math.max(0, Math.min(end, next))
  }

  RowLayout {
    Layout.fillWidth: true
    Text {
      Layout.fillWidth: true
      textFormat: Text.PlainText
      text: "Keyboard shortcuts"
      color: root.foreground
      font.family: Style.font.family
      font.pixelSize: Style.font.title
      font.bold: true
      elide: Text.ElideRight
    }
    Button {
      objectName: "closeShortcuts"
      text: "Esc  Back"
      foreground: root.foreground
      fontSize: Style.font.caption
      horizontalPadding: Style.space(8)
      verticalPadding: Style.space(5)
      Accessible.name: "Back to Localhost"
      onClicked: root.dismissed()
    }
  }

  Item {
    Layout.fillHeight: true
    Layout.fillWidth: true
    Layout.minimumHeight: 0
    implicitHeight: Math.min(content.implicitHeight, Style.space(510))
    Flickable {
      id: scrollView
      objectName: "shortcutList"
      anchors.fill: parent
      anchors.rightMargin: scrollBar.width + Style.space(4)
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
        Component.onCompleted: forceLayout()
        width: scrollView.width
        spacing: Style.space(6)
        Repeater {
          model: [
            ["Navigation"],
            ["Search", "/"],
            ["Move down / up", "↓ ↑  ·  j k  ·  Ctrl+N Ctrl+P"],
            ["First / last row", "Home End  ·  gg G"],
            ["Previous / next action", "← →  ·  h l"],
            ["Run selected action", "Enter"],
            ["Leave search, clear filters or go back", "Esc"],
            ["Server actions"],
            ["Copy local URL", "y  ·  Ctrl+C"],
            ["Copy LAN URL", "Ctrl+Shift+C"],
            ["Show QR code", "q"],
            ["Open terminal / editor", "t  ·  e"],
            ["Restart server", "Alt+R"],
            ["Stop server", "Delete"],
            ["Stop with empty search", "Ctrl+K"],
            ["Open failed restart log", "Ctrl+L"],
            ["Grouped projects"],
            ["Next / previous project", "Tab  ·  Shift+Tab"],
            ["Jump down / up a project", "J K  ·  Ctrl+↓ Ctrl+↑"],
            ["Fold / expand", "zc zo  ·  Ctrl+←/→"],
            ["Fold / expand all", "zM zR  ·  Ctrl+Shift+←/→"],
            ["Toggle current fold", "za"],
            ["Toggle selected header", "Space  ·  Enter"],
            ["Select Stop all on header", "→  ·  l"],
            ["Activate Stop all", "Space  ·  Enter"],
            ["Leave Stop all", "←  ·  h  ·  Esc"],
            ["Panel"],
            ["Settings", "Ctrl+,"],
            ["Refresh servers", "Ctrl+R"],
            ["Toggle this reference", "?"],
            ["Scroll this reference", "↑ ↓  ·  j k  ·  PgUp PgDn"],
            ["First / last shortcut", "Home  ·  End"],
            ["Change confirmation choice", "← →  ·  h l  ·  Tab"],
            ["Accept choice / cancel", "Enter  ·  Esc"],
            ["Copy LAN URL in QR view", "Ctrl+C"],
            ["Close QR view", "Esc"]
          ]
          RowLayout {
            required property var modelData
            required property int index
            readonly property bool heading: modelData.length === 1
            width: content.width
            spacing: Style.space(10)
            Text {
              Layout.fillWidth: true
              Layout.minimumWidth: 0
              topPadding: parent.heading && parent.index ? Style.space(10) : 0
              textFormat: Text.PlainText
              text: parent.modelData[0]
              color: parent.heading ? Theme.Color.accent : root.foreground
              font.family: Style.font.family
              font.pixelSize: Style.font.body
              font.bold: parent.heading
              wrapMode: Text.Wrap
            }
            Text {
              visible: !parent.heading
              Layout.maximumWidth: content.width * 0.53
              textFormat: Text.PlainText
              text: parent.modelData[1] || ""
              color: root.foreground
              font.family: Style.font.family
              font.pixelSize: Style.font.caption
              horizontalAlignment: Text.AlignRight
              wrapMode: Text.Wrap
            }
          }
        }
      }
    }
    ListEdgeFades { anchors.fill: scrollView; view: scrollView }
  }
}

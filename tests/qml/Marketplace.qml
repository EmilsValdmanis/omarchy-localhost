import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Theme
import qs.Ui
import "Plugin/qml" as PluginUi

Rectangle {
  id: scene
  width: 1280
  height: 720
  color: "#0b100f"

  property alias panel: panel
  property alias wallpaper: wallpaper
  property string key: ""
  property real press: 0
  property real panelHeight: 0
  property real reveal: 0
  property var qrRows: []
  property var sharedServer: null

  Image {
    id: wallpaper
    x: -192; y: 150
    width: 928; height: 522
    source: Quickshell.env("LOCALHOST_PREVIEW_WALLPAPER")
    sourceSize.width: 1856
    fillMode: Image.PreserveAspectCrop
  }
  Rectangle {
    anchors.fill: parent
    gradient: Gradient {
      GradientStop { position: 0.21; color: scene.color }
      GradientStop { position: 0.35; color: Qt.alpha(scene.color, 0.90) }
      GradientStop { position: 0.47; color: Qt.alpha(scene.color, 0.08) }
      GradientStop { position: 0.62; color: Qt.alpha(scene.color, 0) }
      GradientStop { position: 0.85; color: Qt.alpha(scene.color, 0.90) }
      GradientStop { position: 0.93; color: scene.color }
    }
  }
  Rectangle {
    anchors.fill: parent
    gradient: Gradient {
      orientation: Gradient.Horizontal
      GradientStop { position: 0.43; color: Qt.alpha(scene.color, 0) }
      GradientStop { position: 0.57; color: scene.color }
      GradientStop { position: 1; color: "#121c19" }
    }
  }

  component LabelText: Text {
    textFormat: Text.PlainText
    font.family: "iA Writer Quattro S"
    color: "#f5f4eb"
  }

  Row {
    x: 54; y: 60
    spacing: 14
    PluginUi.PaintedGlyph {
      width: 30; height: 30
      text: "\ue900"
      fontFamily: "omarchy"
      fontSize: 30
      paintedSize: 28
      color: Theme.Color.accent
    }
    LabelText {
      text: "OMARCHY"
      color: Theme.Color.accent
      font.pixelSize: 20
      font.letterSpacing: 4
      font.bold: true
      anchors.verticalCenter: parent.verticalCenter
    }
  }
  LabelText {
    x: 48; y: 86
    text: "Localhost"
    font.pixelSize: 104
    font.letterSpacing: -5
    font.bold: true
    Rectangle {
      x: parent.width + 10; y: parent.baselineOffset - height
      width: 50; height: 10
      color: Theme.Color.accent
    }
  }
  LabelText {
    x: 54; y: 222
    text: "Your dev servers in the bar."
    font.pixelSize: 28
    color: Theme.Color.foreground
  }

  Row {
    x: 54; y: 604
    spacing: 52
    Repeater {
      model: [["/", "Search"], ["↓", "Select"], ["Q", "Share"]]
      Row {
        required property int index
        required property var modelData
        id: shortcut
        property bool isEscape: index === 0 && scene.key === "Esc"
        property bool active: scene.key === modelData[0] || isEscape
        width: 136
        spacing: 14
        Rectangle {
          width: 48; height: 48; radius: 8
          scale: shortcut.active ? 1 - scene.press * 0.12 : 1
          color: parent.active ? Theme.Color.accent : "#182421"
          border.color: parent.active ? Theme.Color.accent : "#66847b"
          LabelText {
            anchors.centerIn: parent
            text: shortcut.isEscape ? "Esc" : shortcut.modelData[0]
            font.family: Style.font.family
            font.pixelSize: shortcut.isEscape ? 18 : 26
            font.bold: true
            color: shortcut.active ? scene.color : "#f5f4eb"
          }
        }
        LabelText {
          anchors.verticalCenter: parent.verticalCenter
          text: shortcut.isEscape ? "Done" : shortcut.modelData[1]
          font.pixelSize: 22
          color: parent.active ? Theme.Color.accent : Theme.Color.foreground
        }
      }
    }
  }

  BorderSurface {
    id: card
    x: Math.round(940 - width / 2)
    y: Math.round((scene.height - height) / 2)
    width: panel.implicitWidth + Style.spacing.popupPadding * 2
    height: (scene.panelHeight || panel.implicitHeight) + Style.spacing.popupPadding * 2
    opacity: 1 - scene.reveal
    color: Theme.Color.popups.background
    radius: Style.cornerRadius
    borderSpec: Border.surfaceSpec("popups", "border", Theme.Color.popups.border, 2)
    PluginUi.ServerPanel {
      id: panel
      anchors.fill: parent
      anchors.margins: Style.spacing.popupPadding
      systemCpu: ({ cores: 4, percent: 56.4 })
      systemMemory: ({ totalBytes: 16 * 1073741824, availableBytes: 2.7 * 1073741824 })
      onQrRequested: server => scene.sharedServer = server
    }
  }
  Rectangle {
    anchors.centerIn: card
    width: card.width; height: content.height + 84
    color: Theme.Color.popups.background
    border.color: Theme.Color.popups.border
    radius: Style.cornerRadius
    opacity: scene.reveal
    scale: 0.96 + scene.reveal * 0.04
    PluginUi.QrContent {
      id: content
      anchors.centerIn: parent
      width: implicitWidth; height: implicitHeight
      qrState: ({
        projectName: scene.sharedServer?.name || "",
        url: scene.sharedServer?.lanUrl || "",
        error: "", loading: false, showingQr: true,
        qrRows: scene.qrRows, qrSize: scene.qrRows.length
      })
    }
  }
}

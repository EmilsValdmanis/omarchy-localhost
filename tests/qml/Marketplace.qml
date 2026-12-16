import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Theme
import qs.Ui
import "Plugin/qml" as PluginUi

Rectangle {
  id: scene
  // The desktop grid crops the sides of this 3:1 banner to about 2:1.
  width: 2160
  height: 720
  color: "#0b100f"

  property alias panel: panel
  property alias wallpaper: wallpaper
  readonly property list<Item> foregroundItems: [brand, title, caption, card, result, sharing, phone]
  property int step: 0
  property bool exitingSearch: false
  property real captionOpacity: 1
  property real focusAmount: 0
  property real phoneIn: 0
  property real scan: 0
  property real loaded: 0
  property real panelHeight: 0
  property real reveal: 0
  property var qrRows: []
  property var sharedServer: null

  Image {
    id: wallpaper
    x: 142; y: 130
    width: 1024; height: 576
    source: Quickshell.env("LOCALHOST_PREVIEW_WALLPAPER")
    sourceSize.width: 2048
    fillMode: Image.PreserveAspectCrop
  }
  // Extend the city lights behind the right side of the panel.
  Image {
    anchors.right: parent.right
    width: 600; height: parent.height
    source: wallpaper.source
    sourceSize: Qt.size(2048, 1152)
    sourceClipRect: Qt.rect(0, 0, 496, 1152)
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
      GradientStop { position: 0.07; color: scene.color }
      GradientStop { position: 0.20; color: Qt.alpha(scene.color, 0) }
      GradientStop { position: 0.44; color: Qt.alpha(scene.color, 0) }
      GradientStop { position: 0.53; color: scene.color }
      GradientStop { position: 0.73; color: scene.color }
      GradientStop { position: 0.86; color: Qt.alpha(scene.color, 0.48) }
      GradientStop { position: 1; color: scene.color }
    }
  }

  component LabelText: Text {
    textFormat: Text.PlainText
    font.family: "iA Writer Quattro S"
    color: "#f5f4eb"
  }

  Row {
    id: brand
    x: 420; y: 60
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
    id: title
    x: 414; y: 86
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
  // Pair each caption with the key or result being demonstrated.
  Item {
    id: caption
    x: 420; y: 210 + 12 * (1 - scene.captionOpacity)
    width: childrenRect.width
    height: childrenRect.height
    opacity: scene.captionOpacity
    LabelText {
      text: ["Manage dev servers.", "Search by branch.", "Pick the web app.", "Test on your phone."][scene.step]
      font.pixelSize: 41
      color: Theme.Color.foreground
    }
    Row {
      y: 378
      spacing: 22
      Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: scene.step === 0 ? 20 : 64
        height: width
        radius: 10
        color: scene.step === 0 ? "#98d2b7" : Theme.Color.accent
        LabelText {
          anchors.centerIn: parent
          text: scene.exitingSearch ? "Esc" : ["", "/", "↓", "Q"][scene.step]
          font.family: Style.font.family
          font.pixelSize: scene.exitingSearch ? 26 : 38
          font.bold: true
          color: scene.color
        }
      }
      LabelText {
        anchors.verticalCenter: parent.verticalCenter
        text: ["4 servers · 2 branches", panel.query, "localhost:" + (panel.currentServer?.port || ""), "Share over Wi-Fi"][scene.step]
        font.family: Style.font.family
        font.pixelSize: scene.step === 0 ? 34 : 40
        Rectangle {
          visible: scene.step === 1 && !scene.exitingSearch
          anchors.left: parent.right
          anchors.leftMargin: 4
          anchors.verticalCenter: parent.verticalCenter
          color: Theme.Color.accent
          width: 4; height: 44
        }
      }
    }
  }

  BorderSurface {
    id: card
    x: Math.round(1344 - width / 2)
    y: Math.round((scene.height - height) / 2)
    width: panel.implicitWidth + Style.spacing.popupPadding * 2
    height: (scene.panelHeight || panel.implicitHeight) + Style.spacing.popupPadding * 2
    opacity: (1 - scene.reveal) * (1 - scene.focusAmount * 0.55)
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
  // Enlarge the selected result so the branch and port read at grid size.
  Rectangle {
    id: result
    x: card.x - 26
    y: card.y + card.height - 197 - 52 * scene.focusAmount
    width: card.width + 52; height: 166
    radius: 12
    color: "#182421"
    border.color: Theme.Color.accent
    border.width: 3
    scale: 0.84 + 0.16 * scene.focusAmount
    opacity: scene.focusAmount
    PluginUi.PaintedGlyph {
      x: 34; y: 33; width: 32; height: 32
      text: "\uf126"; fontSize: 34; paintedSize: 32
      color: Theme.Color.accent
    }
    LabelText {
      x: 82; y: 23
      text: panel.currentServer?.gitBranch || ""
      font.pixelSize: 36
      color: Theme.Color.accent
    }
    LabelText {
      x: 34; y: 73
      text: panel.currentServer?.name || ""
      font.family: Style.font.family
      font.bold: true
      font.pixelSize: 46
    }
    LabelText {
      anchors.right: parent.right
      anchors.rightMargin: 34
      anchors.verticalCenter: parent.verticalCenter
      text: ":" + (panel.currentServer?.port || "")
      font.family: Style.font.family
      font.pixelSize: 60
      font.bold: true
      color: "#98d2b7"
    }
  }

  Rectangle {
    id: sharing
    // Make room for the phone before its camera view appears.
    readonly property real slide: Math.min(1, scene.phoneIn / 0.8)
    anchors.centerIn: card
    anchors.horizontalCenterOffset: -152 * slide
    width: card.width - 217 * slide; height: content.height + 84
    color: Theme.Color.popups.background
    border.color: Theme.Color.popups.border
    border.width: 2
    radius: Style.cornerRadius
    opacity: scene.reveal
    scale: 0.96 + scene.reveal * 0.04 - 0.13 * slide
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

  DemoPhone {
    id: phone
    readonly property real entrance: Math.max(0, (scene.phoneIn - 0.55) / 0.45)
    x: 1396 + 42 * (1 - entrance)
    y: 48 + 30 * (1 - entrance)
    opacity: entrance * scene.reveal
    rows: scene.qrRows
    address: (scene.sharedServer?.lanUrl || "").replace("http://", "")
    scan: scene.scan
    loaded: scene.loaded
  }
}

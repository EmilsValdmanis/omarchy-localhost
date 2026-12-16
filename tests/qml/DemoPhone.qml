import QtQuick
import Quickshell
import qs.Commons
import "Plugin/qml" as PluginUi

// Illustrated mobile browser for the sample app in the sharing sequence.
Rectangle {
  id: phone
  required property var rows
  required property string address
  required property real scan
  required property real loaded
  width: 324; height: 624
  radius: 44
  color: "#090e0d"
  border.color: "#91a79f"
  border.width: 4

  component Type: Text {
    textFormat: Text.PlainText
    font.family: "iA Writer Quattro S"
    color: "#111914"
    font.pixelSize: 21
  }

  Rectangle {
    anchors.fill: parent
    anchors.margins: 13
    radius: 32
    color: "#142420"
    opacity: 1 - phone.loaded
    PluginUi.QrCode {
      anchors.centerIn: parent
      rows: phone.rows
      moduleSize: 6
    }
    Repeater {
      model: 4
      Item {
        required property int index
        x: index % 2 ? 262 : 36
        y: index > 1 ? 412 : 186
        rotation: [0, 90, 270, 180][index]
        Rectangle { width: 28; height: 5; color: "#98d2b7" }
        Rectangle { width: 5; height: 28; color: "#98d2b7" }
      }
    }
    Rectangle {
      x: 30; y: 190 + phone.scan * 216
      width: 238; height: 5
      color: "#47f5cc"
    }
    Type {
      anchors.horizontalCenter: parent.horizontalCenter
      y: 464
      text: "Scan QR code"
      color: "#f5f4eb"
    }
  }

  Rectangle {
    anchors.fill: parent
    anchors.margins: 13
    radius: 32
    opacity: phone.loaded
    color: "#f5f2e7"
    Type {
      x: 20; y: 44
      text: "ATLAS"
      font.pixelSize: 23
      font.bold: true
      font.italic: true
      font.letterSpacing: 3
    }
    Type {
      x: 20; y: 88
      text: "Checkout"
      font.pixelSize: 39
      font.bold: true
      font.letterSpacing: -1
    }
    Image {
      y: 156; width: parent.width; height: 184
      source: Quickshell.env("LOCALHOST_PREVIEW_WALLPAPER")
      sourceSize.width: 640
      fillMode: Image.PreserveAspectCrop
    }
    Type { x: 20; y: 364; text: "Wedge GT"; font.bold: true }
    Type { x: 220; y: 364; text: "$180" }
    Type { x: 20; y: 401; text: "1-day rental"; font.pixelSize: 17; color: "#55635b" }
    Rectangle {
      x: 20; y: 453; width: parent.width - 40; height: 56; radius: 9
      color: "#e87b62"
      Type { anchors.centerIn: parent; text: "Book now"; font.bold: true }
    }
    Rectangle {
      x: 18; y: 533; width: parent.width - 36; height: 38; radius: 19
      color: "#d8dacf"
      Type {
        anchors.centerIn: parent
        text: phone.address
        font.family: Style.font.family
        font.pixelSize: 16
      }
    }
  }
  Rectangle {
    anchors.horizontalCenter: parent.horizontalCenter
    y: 24; width: 82; height: 18; radius: 9; color: phone.color
  }
}

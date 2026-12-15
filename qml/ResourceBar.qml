pragma ComponentBehavior: Bound

import QtQuick
import qs.Commons
import qs.Ui

Rectangle {
  id: bar
  required property var segments
  required property color foreground
  required property bool panelActive
  readonly property color freeColor: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.12)
  implicitHeight: Style.space(9)
  radius: height / 2
  color: segments.length ? "transparent" : freeColor
  border.width: Math.max(1, Style.spacing.hairline)
  border.color: Qt.darker(foreground, 1.4)
  readonly property int hoveredSegment: {
    if (!panelActive || !visible || width <= 0) return -1
    if (!barHover.hovered) return -1
    var fraction = barHover.point.position.x / width
    var end = 0
    for (let index = 0; index < segments.length; index++) {
      end += segments[index].fraction
      if (fraction < end) return index
    }
    return -1
  }
  HoverHandler { id: barHover }

  Canvas {
    anchors.fill: parent
    anchors.margins: bar.border.width
    antialiasing: true
    property var segments: bar.segments
    property int hoveredSegment: bar.hoveredSegment
    onHoveredSegmentChanged: requestPaint()
    onSegmentsChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
      var context = getContext("2d")
      context.clearRect(0, 0, width, height)
      if (width <= 0 || height <= 0) return
      var radius = Math.min(width, height) / 2
      context.save()
      context.beginPath()
      context.moveTo(radius, 0)
      context.lineTo(width - radius, 0)
      context.arc(width - radius, radius, radius, -Math.PI / 2, Math.PI / 2)
      context.lineTo(radius, height)
      context.arc(radius, radius, radius, Math.PI / 2, Math.PI * 1.5)
      context.closePath()
      context.clip()
      var offset = 0
      for (let index = 0; index < segments.length; index++) {
        let segmentWidth = width * segments[index].fraction
        context.globalAlpha = hoveredSegment < 0 || hoveredSegment === index ? 1 : 0.25
        context.fillStyle = String(hoveredSegment === index && index === segments.length - 1
          ? Qt.rgba(bar.foreground.r, bar.foreground.g, bar.foreground.b, 0.3)
          : bar.freeColor)
        context.fillRect(offset, 0, segmentWidth, height)
        context.fillStyle = String(segments[index].color)
        context.fillRect(offset, 0, segmentWidth, height)
        offset += segmentWidth
      }
      context.restore()
    }
  }

  PanelToolTip {
    objectName: "resourceTooltip"
    visible: bar.hoveredSegment >= 0
    text: bar.segments[bar.hoveredSegment]?.tip || ""
  }
}

import QtQuick
import qs.Commons
import qs.Commons as Theme

Canvas {
  id: root
  property real minimumPeak: 0
  property var samples: []
  property var times: []
  property color lineColor: Theme.Color.accent

  implicitWidth: Style.space(48)
  implicitHeight: Style.space(20)
  antialiasing: true
  onMinimumPeakChanged: requestPaint()
  onSamplesChanged: requestPaint()
  onTimesChanged: requestPaint()
  onLineColorChanged: requestPaint()
  onWidthChanged: requestPaint()
  onHeightChanged: requestPaint()

  onPaint: {
    var context = getContext("2d")
    context.clearRect(0, 0, width, height)
    if (!samples || !samples.length || width < 4 || height < 4) return

    var low = minimumPeak > 0 ? 0 : Math.min.apply(null, samples)
    var high = Math.max(minimumPeak, Math.max.apply(null, samples))
    var span = high - low
    var inset = 3
    var elapsed = times.length === samples.length ? times[times.length - 1] - times[0] : 0
    context.beginPath()
    for (let index = 0; index < samples.length; index++) {
      let fraction = elapsed > 0 ? (times[index] - times[0]) / elapsed : index / Math.max(1, samples.length - 1)
      let x = inset + fraction * (width - inset * 2)
      let y = span ? height - inset - (samples[index] - low) / span * (height - inset * 2)
        : height / 2
      if (index === 0) context.moveTo(x, y)
      else context.lineTo(x, y)
    }
    context.strokeStyle = String(lineColor)
    context.lineWidth = 1.5
    context.stroke()

    var lastY = span ? height - inset - (samples[samples.length - 1] - low) / span
      * (height - inset * 2) : height / 2
    context.beginPath()
    context.arc(width - inset, lastY, 2, 0, Math.PI * 2)
    context.fillStyle = String(lineColor)
    context.fill()
  }
}

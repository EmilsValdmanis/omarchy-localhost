import QtQuick
import QtTest
import Quickshell
import qs.Commons
import qs.Commons as Theme
import qs.Ui
import "Plugin/qml" as PluginUi
import "Plugin/qml/Servers.js" as Servers

ShellRoot {
  FloatingWindow {
    visible: true
    implicitWidth: 1600
    implicitHeight: 900
    color: Theme.Color.background

    TestCase {
      id: tests
      visible: true
      anchors.fill: parent
      name: "Previews"
      when: true
      property string output: Quickshell.env("LOCALHOST_PREVIEW_DIR")

      PluginUi.QrService { id: qr }

      component Copy: Text {
        textFormat: Text.PlainText
        color: Theme.Color.foreground
        font.family: "iA Writer Quattro S"
        font.italic: false
        font.weight: Font.Normal
        font.pixelSize: 24
      }

      Rectangle {
        id: poster
        width: 1600
        height: 900
        color: Theme.Color.background

        Image {
          id: wallpaper
          anchors.fill: parent
          source: Quickshell.env("LOCALHOST_PREVIEW_WALLPAPER")
          fillMode: Image.PreserveAspectCrop
          asynchronous: false
        }
        Rectangle {
          anchors.fill: parent
          gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Qt.alpha(Theme.Color.background, 0.88) }
            GradientStop { position: 1; color: Qt.alpha(Theme.Color.background, 0.45) }
          }
        }

        FontMetrics { id: titleMetrics; font: title.font }
        Copy {
          id: title
          x: 108
          y: card.y - baselineOffset - titleMetrics.tightBoundingRect(text).y
          text: "Localhost"
          font.pixelSize: 84
          font.weight: Font.Bold
          font.letterSpacing: -3
        }
        Item {
          x: 112
          y: title.y + title.baselineOffset + titleMetrics.tightBoundingRect(title.text).y + titleMetrics.tightBoundingRect(title.text).height
            + 20 - attribution.baselineOffset - attributionMetrics.tightBoundingRect(attribution.text).y
          width: attribution.width + 12 + omarchyLogo.width
          height: attribution.height
          FontMetrics { id: attributionMetrics; font: attribution.font }
          Copy {
            id: attribution
            text: "for Omarchy"
            color: Theme.Color.accent
            font.pixelSize: 22
          }
          PluginUi.PaintedGlyph {
            id: omarchyLogo
            x: attribution.width + 12
            y: attribution.baselineOffset + attributionMetrics.tightBoundingRect("H").y
              + attributionMetrics.tightBoundingRect("H").height / 2 - height / 2
            width: 24; height: 24
            text: "\ue900"
            fontFamily: "omarchy"
            fontSize: 24
            paintedSize: 22
            color: Theme.Color.accent
          }
        }
        Copy {
          x: 112; y: 278
          text: "Your dev servers, in one place."
          color: Theme.Color.foreground
          font.pixelSize: 25
        }

        Column {
          id: features
          x: 112; y: 337
          spacing: 8
          Repeater {
            model: [
              "Automatic server & framework detection",
              "Git branches for active worktrees",
              "Compose dependency health",
              "Live CPU & RAM trends",
              "Open locally, share over LAN",
              "Multi-term search & keyboard shortcuts"
            ]
            Row {
              required property string modelData
              spacing: 17
              Copy { text: "•"; color: Theme.Color.accent; font.pixelSize: 21 }
              Copy { text: modelData; font.pixelSize: 21 }
            }
          }
        }

        Rectangle {
          id: qrCard
          x: 112
          y: Math.max(Math.round(card.y + card.height * card.scale - height),
            features.y + features.height + 42)
          width: 506; height: 209
          color: Theme.Color.popups.background
          border.color: Qt.alpha(Theme.Color.popups.border, 0.45)
          radius: Style.cornerRadius
          PluginUi.QrCode {
            id: qrCode
            x: 22 + Math.floor((165 - width) / 2)
            y: 22 + Math.floor((165 - height) / 2)
            rows: qr.qrRows
            moduleSize: qr.qrSize > 0 ? Math.max(1, Math.floor(165 / qr.qrSize)) : 1
          }
          Copy {
            x: 211; y: 53
            text: "Share to phone"
            font.pixelSize: 22
          }
          Copy {
            x: 211; y: 95
            text: "192.168.1.42:3000"
            font.family: "JetBrainsMono Nerd Font"
            color: Theme.Color.accent
            font.pixelSize: 15
          }
          Copy {
            x: 211; y: 136
            text: "Same Wi-Fi. One scan."
            color: Qt.darker(Theme.Color.foreground, 1.4)
            font.pixelSize: 16
          }
        }

        BorderSurface {
          id: card
          x: 840; y: 62
          width: panel.implicitWidth + Style.spacing.popupPadding * 2
          height: panel.implicitHeight + Style.spacing.popupPadding * 2
          scale: 1.12
          transformOrigin: Item.TopLeft
          color: Theme.Color.popups.background
          radius: Style.cornerRadius
          borderSpec: Border.surfaceSpec("popups", "border", Theme.Color.popups.border, 2)
          PluginUi.ServerPanel {
            id: panel
            anchors.fill: parent
            anchors.margins: Style.spacing.popupPadding
            systemCpu: ({ cores: 4, percent: 56.4 })
            systemMemory: ({ totalBytes: 16 * 1073741824, availableBytes: 2.7 * 1073741824 })
          }
        }
      }

      function initTestCase() {
        Theme.Color.loadColors(Quickshell.env("LOCALHOST_PREVIEW_COLORS"))
        Theme.Color.shellValues = Theme.Color.parseShell(Quickshell.env("LOCALHOST_PREVIEW_SHELL"))
        Style.applyShellValues(Theme.Color.shellValues)
        Style.fontBaseSize = 12
        Style.spacingScale = 1
        Style.fontFamily = "JetBrainsMono Nerd Font"
        Style.cornerRadius = 6
        var demo = [
          ["@atlas/web", "TanStack Start", "tanstack", 3000, "atlas", "apps/web", true],
          ["@atlas/docs", "Docusaurus", "docusaurus", 3001, "atlas", "apps/docs", true],
          ["atlas / api", "Docker", "docker", 8000, "atlas", "services/api", true],
          ["@atlas/web", "TanStack Start", "tanstack", 3002, "worktrees/atlas", "apps/web", false],
          ["@atlas/ui", "Storybook", "storybook", 6006, "worktrees/atlas", "packages/ui", false],
          ["@atlas/api", "FastAPI", "fastapi", 8001, "worktrees/atlas", "services/api", true]
        ]
        var trends = [
          [0.80, 0.83, 0.81, 0.88, 0.91, 0.97, 0.95, 1],
          [1.15, 1.13, 1.11, 1.07, 1.08, 1.04, 1.02, 1],
          [0.98, 1.01, 0.99, 1.02, 1.01, 1.00, 1.01, 1],
          [0.76, 0.83, 0.80, 0.89, 0.94, 0.92, 0.98, 1],
          [0.96, 0.98, 1.01, 1.00, 0.98, 1.02, 1.01, 1],
          [1.10, 1.07, 1.08, 1.04, 1.03, 1.02, 1.01, 1]
        ]
        var cpuTrends = [
          [4, 9, 62, 19, 8, 41, 28, 12.5],
          [0, 0, 4, 0, 0, 0, 1, 0.3],
          [13, 16, 10, 52, 33, 8, 10, 6.2],
          [8, 14, 58, 106, 82, 89, 143, 126],
          [5, 37, 14, 6, 24, 8, 6, 3.8],
          [0, 0, 3, 0, 10, 0, 0, 0]
        ]
        // Fixed process identities spread the demo hues around the theme accent.
        // Sequential fallback IDs hash into almost identical teal/pink pairs.
        var processIds = [4124, 4203, 4268, 4102, 4249, 4289]
        var servers = []
        for (var i = 0; i < demo.length; i++) {
          var row = demo[i]
          servers.push(Servers.normalizeServer({
            serverId: "demo-" + i, name: row[0], framework: row[1], frameworkId: row[2],
            pid: i === 2 ? 0 : processIds[i], startTime: i === 2 ? 0 : 100,
            source: i === 2 ? "docker" : "process", containerId: i === 2 ? "aebcde000033" : "",
            dependencyStates: i === 2 ? "api running\npostgres healthy\nredis exited" : "",
            port: row[3], projectRoot: "/work/" + row[4], projectPath: row[5],
            gitCommonDir: "/work/atlas/.git", gitBranch: row[4] === "atlas" ? "main" : "checkout-redesign",
            cpuPercent: cpuTrends[i][7], cpuHistory: cpuTrends[i],
            memoryBytes: [445, 186, 92, 612, 205, 150][i] * 1048576,
            memoryHistory: trends[i].map(function(factor) {
              return Math.round([445, 186, 92, 612, 205, 150][i] * factor * 1048576)
            }),
            cwd: "/work/" + row[4] + "/" + row[5], lanAvailable: row[6],
            localUrl: "http://localhost:" + row[3], lanUrl: "http://192.168.1.42:" + row[3]
          }))
        }
        panel.servers = servers
        panel.rebuildFilteredModel()
        // A preview-only easter egg for anyone who scans the marketplace image.
        qr.open(JSON.stringify({ name: "Atlas / web", url: "https://youtu.be/oHg5SJYRHA0" }))
        mouseMove(tests, 1590, 890)
        wait(300)
      }

      function test_preview() {
        tryCompare(wallpaper, "status", Image.Ready)
        compare(panel.resultCount, 6)
        compare(panel.projectCount, 2)
        compare(panel.groups["/work/atlas"].branch, "main")
        compare(panel.groups["/work/worktrees/atlas"].branch, "checkout-redesign")
        var hues = []
        for (var index = 0; index < panel.servers.length; index++) {
          var hue = panel.colorForServer(panel.servers[index]).hslHue
          for (var previous = 0; previous < hues.length; previous++) {
            var distance = Math.abs(hue - hues[previous])
            verify(Math.min(distance, 1 - distance) > 0.12, "demo server colors are distinct")
          }
          hues.push(hue)
        }
        tryVerify(function() { return qr.showingQr }, 5000)
        verify(card.x + card.width * card.scale <= poster.width - 60)
        verify(card.y + card.height * card.scale < 800)
        verify(qrCode.y + qrCode.height <= 210)
        if (features.y + features.height + 20 >= qrCard.y)
          console.error("Feature list overlaps QR card", features.height, qrCard.y)
        verify(features.y + features.height + 20 < qrCard.y)
        compare(title.y + title.baselineOffset + titleMetrics.tightBoundingRect(title.text).y, card.y)
        waitForRendering(poster)
        wait(100)
        var api = findChild(panel, "serverList").itemAtIndex(3)
        verify(findChild(api, "composeProblemDot").visible)
        verify(!findChild(api, "composeDependencyTooltip").visible)
        var screenshot = grabImage(poster)
        compare(screenshot.width, 1600)
        compare(screenshot.height, 900)
        screenshot.save(output + "/preview.png")
      }

      function cleanupTestCase() { qr.close() }
      onCompletedChanged: if (completed) console.log("LOCALHOST_PREVIEWS " + JSON.stringify({ failed: qtest_results.failCount }))
    }
  }
}

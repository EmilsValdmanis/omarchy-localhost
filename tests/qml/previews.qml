import QtQuick
import QtTest
import Quickshell
import qs.Commons
import qs.Commons as Theme
import "Plugin/qml" as PluginUi
import "Plugin/qml/Servers.js" as Servers

ShellRoot {
  FloatingWindow {
    visible: true
    implicitWidth: scene.width
    implicitHeight: scene.height
    color: Theme.Color.background

    TestCase {
      id: tests
      visible: true
      anchors.fill: parent
      name: "Previews"
      when: true
      property string output: Quickshell.env("LOCALHOST_PREVIEW_DIR")
      property var delays: []

      PluginUi.QrService { id: qr }

      Marketplace { id: scene }

      function initTestCase() {
        Theme.Color.loadColors(Quickshell.env("LOCALHOST_PREVIEW_COLORS"))
        Theme.Color.shellValues = Theme.Color.parseShell(Quickshell.env("LOCALHOST_PREVIEW_SHELL"))
        Style.applyShellValues(Theme.Color.shellValues)
        Style.fontBaseSize = 15
        Style.spacingScale = 1
        Style.fontFamily = "JetBrainsMono Nerd Font"
        Style.cornerRadius = 6
        // A preview-only easter egg for anyone who scans the image.
        qr.open(JSON.stringify({ name: "@atlas/ui", url: "https://youtu.be/oHg5SJYRHA0" }))
        mouseMove(tests, 10, 10)
      }

      function demoServers() {
        function server(name, framework, frameworkId, port, path, pid, main, cpu, memory, trends) {
          var root = main ? "/work/atlas" : "/work/worktrees/atlas"
          var bytes = memory * 1048576
          return Servers.normalizeServer({
            serverId: "demo-" + port, name: "@atlas/" + name, framework, frameworkId,
            pid, startTime: 100, source: "process", port, projectRoot: root, projectPath: path,
            gitCommonDir: "/work/atlas/.git", gitBranch: main ? "main" : "checkout-redesign",
            cpuPercent: cpu[cpu.length - 1], cpuHistory: cpu,
            memoryBytes: bytes, memoryHistory: trends.map(factor => Math.round(bytes * factor)),
            cwd: root + "/" + path, lanAvailable: port !== 3002,
            localUrl: "http://localhost:" + port, lanUrl: "http://192.168.1.42:" + port
          })
        }
        // Fixed process identities spread the demo hues around the theme accent.
        return [
          server("web", "TanStack Start", "tanstack", 3000, "apps/web", 4124, true,
            [4, 9, 62, 19, 8, 41, 28, 12.5], 445, [0.80, 0.83, 0.81, 0.88, 0.91, 0.97, 0.95, 1]),
          server("docs", "Docusaurus", "docusaurus", 3001, "apps/docs", 4203, true,
            [0, 0, 4, 0, 0, 0, 1, 0.3], 186, [1.15, 1.13, 1.11, 1.07, 1.08, 1.04, 1.02, 1]),
          server("web", "TanStack Start", "tanstack", 3002, "apps/web", 4102, false,
            [8, 14, 58, 106, 82, 89, 143, 126], 612, [0.76, 0.83, 0.80, 0.89, 0.94, 0.92, 0.98, 1]),
          server("ui", "Storybook", "storybook", 6006, "packages/ui", 4249, false,
            [5, 37, 14, 6, 24, 8, 6, 3.8], 205, [0.96, 0.98, 1.01, 1.00, 0.98, 1.02, 1.01, 1])
        ]
      }

      function test_preview() {
        var panel = scene.panel
        var servers = demoServers()
        tryCompare(scene.wallpaper, "status", Image.Ready)
        tryVerify(function() { return qr.showingQr }, 5000)
        scene.qrRows = qr.qrRows
        panel.servers = servers
        panel.focusNavigation()
        tryCompare(panel, "resultCount", 4)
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
        waitForRendering(scene)
        wait(300)

        // Step the animation explicitly so encoding doesn't depend on capture speed.
        function frame(ms) {
          wait(50)
          var image = grabImage(scene)
          compare(image.width, 1280)
          compare(image.height, 720)
          image.save(output + "/" + delays.length + ".png")
          delays.push(ms)
        }
        function press(label, key) {
          scene.key = label
          scene.press = 1
          keyClick(key)
          frame(70)
          scene.press = 0.35
          frame(40)
          scene.press = 0
        }
        function sample(values) {
          panel.servers = panel.servers.map((s, i) => Object.assign({}, s, {
            cpuPercent: values[i], cpuHistory: s.cpuHistory.slice(1).concat(values[i])
          }))
        }

        frame(650)
        sample([38, 1.5, 85, 11])
        frame(550)
        press("/", Qt.Key_Slash)
        tryCompare(panel, "searchMode", true)
        frame(220)
        var fullHeight = panel.implicitHeight
        scene.panelHeight = fullHeight
        for (var c of "CHECKOUT") {
          keyClick(c.charCodeAt(0))
          if (c === "H") {
            tryCompare(panel, "resultCount", 2)
            wait(100)
            for (var i = 1; i <= 5; i++) {
              scene.panelHeight = Math.round(panel.implicitHeight + (fullHeight - panel.implicitHeight) * Math.pow(1 - i / 5, 3))
              frame(40)
            }
          } else {
            frame(120)
          }
        }
        compare(panel.query, "checkout")
        sample([8, 0, 61, 43])
        frame(600)
        press("Esc", Qt.Key_Escape)
        tryCompare(panel, "searchMode", false)
        frame(520)
        press("↓", Qt.Key_Down)
        compare(panel.currentServer.port, 6006)
        frame(1000)
        press("Q", Qt.Key_Q)
        compare(scene.sharedServer.port, 6006)
        frame(100)
        for (var j = 1; j <= 6; j++) {
          scene.reveal = 1 - Math.pow(1 - j / 6, 3)
          frame(j === 6 ? 2200 : 40)
        }

        // Reset behind the QR overlay, then fade back into the first frame.
        panel.servers = servers
        panel.clearSearch()
        panel.selectServerRow(0)
        scene.panelHeight = 0
        scene.key = ""
        wait(300)
        compare(panel.resultCount, 4)
        compare(panel.currentServer.port, 3000)
        for (var k = 1; k < 6; k++) {
          scene.reveal = Math.pow(1 - k / 6, 2)
          frame(40)
        }
      }

      function cleanupTestCase() { qr.close() }
      onCompletedChanged: if (completed) console.log("LOCALHOST_PREVIEWS " + JSON.stringify({ failed: qtest_results.failCount, delays: delays }))
    }
  }
}

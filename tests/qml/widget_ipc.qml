import QtQuick
import QtTest
import Quickshell
import "Plugin" as Plugin
import "Plugin/qml" as Internal
import "Plugin/qml/Servers.js" as Servers
import "Plugin/shared" as Shared

ShellRoot {
  QtObject {
    id: host
    property bool vertical: false
    property int barSize: 28
    property color foreground: "white"
    property color barForeground: "white"
    property color background: "black"
    property color urgent: "red"
    property string fontFamily: "monospace"
    property bool foregroundAnimationEnabled: false
    function hideTooltip(owner) {}
    function moduleWidgets(id) { return Shared.Localhost.widgets }
  }
  Component {
    id: screen
    Plugin.Widget {
      bar: host
      settings: ({ includeDocker: false, showWhenEmpty: true })
    }
  }
  Loader { id: first; active: false; sourceComponent: screen }
  Loader { id: second; active: false; sourceComponent: screen }
  Internal.CommandProcess { id: cli }
  TestCase {
    name: "WidgetIpc"
    when: true
    function runCli(args) {
      verify(cli.start([Quickshell.env("LOCALHOST_CLI")].concat(args)))
      tryCompare(cli, "busy", false, 7000)
      if (cli.completionExitCode !== 0) console.error("CLI failure", cli.errorOutput)
      compare(cli.completionExitCode, 0)
      return cli.output
    }
    function test_shared_lifetime_and_dispatch() {
      first.active = true
      second.active = true
      var radar = first.item.radar
      verify(!!radar)
      verify(radar === second.item.radar)
      verify(!radar.includeDocker)
      second.item.open()
      verify(radar.panelActive)
      second.item.close()
      verify(!radar.panelActive)
      tryVerify(function() { return !!radar.uidError && !!radar.routeWarning })
      radar.catalog = [Servers.normalizeServer({
        id: "42:99:5173", pid: 42, name: "web", port: 5173, cwd: "/tmp/example",
        lanUrl: "http://192.168.1.2:5173", lanInterface: "wlan0", lanSubnet: "192.168.1.0/24", lanAvailable: true,
        gitBranch: "checkout", localUrl: "http://127.0.0.2:5173",
        sites: [{ host: "app.localhost", url: "http://app.localhost:5173/" }]
      })]
      radar.publishResources()
      compare(second.item.serverCount, 1)
      var server = JSON.parse(runCli(["list", "--json"])).servers[0]
      first.item.settings = { includeDocker: false, showWhenEmpty: true, enableLanSharing: false }
      verify(!radar.servers[0].lanAvailable)
      compare(JSON.parse(runCli(["list", "--json"])).servers[0].lanUrl, "")
      verify(second.item.requestEndpoint("qr", server.id, server.lanUrl) !== "ok")
      first.item.settings = { includeDocker: false, showWhenEmpty: true }
      compare(radar.servers[0].lanUrl, server.lanUrl)
      compare(server.gitBranch, "checkout")
      compare(server.cwd, "/tmp/example")
      verify(first.item.requestEndpoint("open", server.id, "https://example.org") !== "ok")
      verify(first.item.requestEndpoint("open", "stale", server.localUrl) !== "ok")
      verify(first.item.requestEndpoint("qr", server.id, server.localUrl) !== "ok")
      verify(first.item.requestEndpoint("stop", server.id, server.localUrl) !== "ok")
      runCli(["open", "web"])
      first.active = false
      tryCompare(Shared.Localhost, "primary", second.item)
      verify(second.item.radar === radar)
      second.item.settings = { includeDocker: false, refreshIntervalSec: 8 }
      compare(radar.refreshIntervalSec, 8)
      runCli(["copy", "app.localhost"])
      verify(second.item.notice.includes("http://app.localhost:5173/"))
      findChild(second.item, "firewallCheckProcess").command = ["printf", "active\nunreadable\n"]
      runCli(["qr", "web"])
      verify(second.item.opened)
      var confirmation = findChild(second.item, "actionConfirmation")
      tryCompare(confirmation, "opened", true)
      verify(confirmation.message.includes("192.168.1.0/24"))
      verify(second.item.requestEndpoint("qr", server.id, server.lanUrl) !== "ok")
      confirmation.canceled()
      second.active = false
      tryCompare(Shared.Localhost, "radar", null)
    }
    onCompletedChanged: if (completed) console.log("WIDGET_RESULT " + JSON.stringify({
      tests: 1, failed: qtest_results.failCount, skipped: qtest_results.skipCount
    }))
  }
}

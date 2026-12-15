import QtQuick
import Quickshell
import "Subject/qml" as PluginUi
import "Subject/qml/Servers.js" as Servers

// Synchronous panel work only. Event-loop dispatch, paint and HTTP probes are excluded.
ShellRoot {
  FloatingWindow {
    visible: true
    implicitWidth: 500
    implicitHeight: 560
    PluginUi.ServerPanel {
      id: panel
      anchors.fill: parent
    }

    function populate(size) {
      var rows = []
      for (let i = 0; i < size; i++) {
        let proxy = size > 16 && i % 12 === 3
        let sites = []
        if (proxy) for (let j = 0; j < 3; j++) {
          let host = "app-" + i + "-" + j + ".localhost"
          sites.push({ host: host, url: "http://" + host + "/" })
        }
        let root = "/work/atlas-" + Math.floor(i / 4)
        let name = ["web", "api", "docs", "worker"][i % 4]
        rows.push({ serverId: "id-" + i, pid: i + 100, startTime: 123,
          port: 3000 + i, projectRoot: root, name: name, cwd: root + "/" + name,
          framework: "Vite", gitBranch: "checkout", localUrl: "http://localhost:" + (3000 + i),
          memoryBytes: 1048576, memoryHistory: Array(30).fill(1048576),
          source: proxy ? "docker" : "process", containerId: proxy ? "container-" + i : "",
          sites: sites })
      }
      panel.servers = rows.map(Servers.normalizeServer)
      panel.rebuildFilteredModel()
    }

    function measure(n, task) {
      for (let i = 0; i < 8; i++) task(i)
      let start = Date.now()
      for (let i = 0; i < n; i++) task(i)
      return (Date.now() - start) / n
    }

    function run() {
      let count = panel.servers.length
      let n = count === 16 ? 144 : 32
      let results = {}
      let queries = ["a", "at", "atl", "atlas", "atlas w", "atlas web", "atlas web 3000", ""]
      results.search = measure(n, function(i) { panel.query = queries[i % queries.length] })
      results.fold = measure(n, function(i) { panel.setProjectCollapsed("/work/atlas-0", i % 2 === 0) })
      results.navigate = measure(n * 4, function(i) { panel.selectEntry(1 + i % count) })
      function sample(i) {
        let rows = panel.servers.slice()
        rows[0] = Object.assign({}, rows[0], { memoryBytes: 1048576 + i })
        panel.systemMemory = { totalBytes: 8589934592, availableBytes: 4294967296 - i }
        panel.servers = rows
        // Flush the normally deferred list rebuild inside the measured interval.
        if (panel.panelActive) panel.rebuildFilteredModel()
      }
      results.refresh = measure(n, sample)
      if (panel.serverCount !== panel.servers.length || panel.memoryStats.serverBytes !== panel.servers.length * 1048576 + n - 1)
        throw new Error("Missing rows or stale memory sample")
      panel.panelActive = false
      let updates = 0
      panel.memoryStatsChanged.connect(function() { updates++ })
      for (let i = 0; i < 10; i++) sample(i)
      results.hiddenUpdates = updates
      console.log("PANEL_BENCH " + JSON.stringify(results))
      Qt.quit()
    }

    Component.onCompleted: {
      populate(Number(Quickshell.env("BENCH_SERVERS")))
      Qt.callLater(run)
    }
  }
}

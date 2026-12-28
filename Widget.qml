pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import qs.Commons
import qs.Ui
import "qml" as Internal
import "shared" as Shared
import "qml/Actions.js" as Actions
import "qml/Diagnostics.js" as Diagnostics
import "qml/Paths.js" as Paths
import "qml/Preferences.js" as Preferences
import "qml/Ports.js" as Ports
import "qml/Sources.js" as Sources

BarWidget {
  id: root
  moduleName: "emils.localhost"

  property string notice: ""
  property bool noticeUrgent: false

  readonly property var radar: Shared.Localhost.radar
  Component.onCompleted: Shared.Localhost.attach(root)
  Component.onDestruction: Shared.Localhost.detach(root)

  readonly property int serverCount: radar?.serverCount || 0
  readonly property var preferences: Preferences.read(settings)
  // Keep the existing setting key so saved preferences survive the badge removal.
  readonly property bool showServerCount: preferences.showCountBadge
  readonly property string countLabel: showServerCount && serverCount > 0 ? String(serverCount) : ""
  readonly property string glyph: "\uf0ac"
  readonly property bool showWhenEmpty: preferences.showWhenEmpty
  readonly property var includedPorts: Ports.parsePortSet(radar?.alwaysIncludePorts || "")
  readonly property bool hasManagedSkippedPorts: {
    return !!radar && radar.diagnostics.some(function(entry) {
      return entry.reason === Diagnostics.REASONS.ignored || entry.serviceKey || includedPorts[entry.port] === true
    })
  }
  readonly property bool opened: card.open
  readonly property string panelScreenName: Screen.name

  visible: panel.showSettings || serverCount > 0 || showWhenEmpty || hasManagedSkippedPorts
    || radar?.actionName === "restart" || !!radar?.failedRestart
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onVisibleChanged: if (!visible) card.open = false

  function showNotice(message, urgent) {
    notice = String(message || "")
    noticeUrgent = urgent === true
    noticeTimer.restart()
  }

  // The host injects a capability-scoped facade; BarWidget types it as QObject.
  function settingsApiFor(host) { return host ? host.shell : null }

  function savePreferences(next, preference) {
    var api = settingsApiFor(bar)
    if (api && typeof api.updateEntryInline === "function" && api.updateEntryInline(moduleName, next)) return true
    showNotice("Could not save the " + preference + " preference.", true)
    return false
  }

  function setServiceSkipped(key, name, cwd, skip) {
    if (!key || (!!radar.skippedServices[key] === skip)) return
    var rules = Object.assign({}, radar.skippedServices)
    if (skip) rules[key] = { name: name, cwd: cwd }
    else delete rules[key]
    if (savePreferences(Object.assign({}, root.settings, { skippedServices: rules }), "service"))
      showNotice((skip ? "Skipped " : "Restored ") + name, false)
  }

  function setPortIncluded(port, include) {
    var next = Ports.portPreferenceSettings(root.settings, port, include)
    if (!next) return
    var changed = next.ignoredPorts !== String(setting("ignoredPorts", ""))
      || next.alwaysIncludePorts !== String(setting("alwaysIncludePorts", ""))
    if (changed && !savePreferences(next, "port")) return
    radar.refresh("action")
    showNotice(include ? "Checking :" + port + " · must respond to HTTP or HTTPS"
      : "Skipped :" + port + " · server is still running", false)
  }

  function openServer(server) {
    var url = Actions.actionUrl(server, false)
    if (url) Quickshell.execDetached(["omarchy-launch-browser", url])
  }

  function copyServer(server, shareOverLan) {
    var url = Actions.actionUrl(server, shareOverLan === true)
    if (!url) return
    Quickshell.execDetached(["wl-copy", url])
    showNotice("Copied " + url, false)
  }

  function showQr(server) {
    if (!preferences.enableLanSharing) return
    card.open = false
    var payload = JSON.stringify({ name: server.name, url: server.lanUrl })
    Qt.callLater(function() {
      Quickshell.execDetached(["omarchy-shell", "shell", "summon", root.moduleName, payload])
    })
  }

  function openQr(server) {
    if (!server || !preferences.enableLanSharing) return
    if (!server.lanAvailable) {
      showNotice("Bind the server to 0.0.0.0 to share it over the LAN", true)
      return
    }
    firewall.requestQr(server, preferences.authorizeFirewallForQr)
  }

  // Only dispatch against a current discovery result. A recycled port or a
  // changed LAN address between CLI selection and dispatch invalidates it.
  function requestEndpoint(action, serverId, url) {
    var server = radar.servers.find(function(row) { return row.serverId === serverId })
    if (!server || !url) return "Server changed. Run the command again."
    if (action === "qr") {
      if (!server.lanAvailable || server.lanUrl !== url) return "LAN address changed or unavailable."
      if (panel.pendingAction || firewall.busy || firewall.pendingServer) return "Another confirmation is pending."
      open()
      openQr(server)
      return "ok"
    }
    if (url !== server.localUrl) {
      let site = server.sites.find(function(entry) { return entry.url === url })
      if (!site) return "Site changed. Run the command again."
      server = { localUrl: site.url }
    }
    if (action === "open") openServer(server)
    else if (action === "copy") copyServer(server, false)
    else return "Unsupported action."
    return "ok"
  }

  function open() {
    card.open = true
    radar.scan()
    firewall.refresh()
  }

  function close() { card.open = false }
  function toggle() {
    if (card.open) close()
    else open()
  }

  // One IPC target is shared by the bar widgets on every monitor.
  function ipcPanel(host, focusedScreen = Hyprland.focusedMonitor?.name) {
    var widgets = host && typeof host.moduleWidgets === "function" ? host.moduleWidgets(moduleName) : []
    var target = root
    for (let widget of widgets) {
      if (widget.opened) return widget
      if (focusedScreen && widget.panelScreenName === focusedScreen) target = widget
    }
    return target
  }

  Connections {
    target: root.radar
    function onActionFinished(action, successful, detail, serverId) {
      if (!root.opened) return
      if (action === "restart" && !successful && root.radar.failedRestart?.serverId === serverId) return
      if (root.radar.stoppingProjectRoot === "") root.showNotice(detail, !successful)
    }
  }

  Internal.CommandProcess {
    id: restartLogCheck
    onCompleted: function(exitCode) {
      if (exitCode === 0)
        Quickshell.execDetached(["omarchy-launch-editor", command[2]])
      else
        root.showNotice("The restart log is no longer available.", true)
    }
  }

  Timer {
    id: noticeTimer
    interval: 2800
    repeat: false
    onTriggered: {
      root.notice = ""
      root.noticeUrgent = false
    }
  }

  IpcHandler {
    enabled: Shared.Localhost.primary === root
    target: root.moduleName
    function open(): string { root.ipcPanel(root.bar).open(); return "ok" }
    function close(): string { root.ipcPanel(root.bar).close(); return "ok" }
    function toggle(): string { root.ipcPanel(root.bar).toggle(); return "ok" }
    function refresh(): string { root.radar.refresh(); firewall.refresh(); return "ok" }
    function request(action: string, serverId: string, url: string): string {
      return root.ipcPanel(root.bar).requestEndpoint(action, serverId, url)
    }
    function status(): string {
      var detectedServers = []
      for (let server of root.radar.servers) {
        detectedServers.push({
          id: server.serverId,
          name: server.name,
          framework: server.framework,
          port: server.port,
          pid: server.pid,
          containerId: server.containerId,
          cwd: server.cwd,
          projectRoot: server.projectRoot,
          projectPath: server.projectPath,
          gitBranch: server.gitBranch,
          cwdDeleted: server.cwdDeleted,
          localUrl: server.localUrl,
          sites: server.sites,
          lanUrl: server.lanUrl,
          lanInterface: server.lanInterface,
          lanSubnet: server.lanSubnet,
          restartAvailable: server.restartAvailable,
          restartReason: server.restartReason,
          source: server.source
        })
      }
      return JSON.stringify({
        serverCount: root.serverCount,
        servers: detectedServers,
        scanning: root.radar.scanning,
        scanError: root.radar.scanError,
        warnings: root.radar.warnings,
        diagnostics: root.radar.diagnostics,
        scanSummary: root.radar.scanSummary,
        lanIp: root.radar.lanIp,
        lanInterface: root.radar.lanInterface,
        lanSubnet: root.radar.lanSubnet,
        managedFirewallRules: firewall.managedRules,
        firewallRulesUnreadable: firewall.rulesUnreadable
      })
    }
  }

  Internal.FirewallService {
    id: firewall
    onNoticeRequested: function(message, urgent) { root.showNotice(message, urgent) }
    onAuthorizationRequested: function(server) { panel.requestFirewallAuthorization(server) }
    onQrReady: function(server) { root.showQr(server) }
  }

  WidgetButton {
    id: button
    objectName: "localhostBarButton"
    anchors.fill: parent
    bar: root.bar
    text: root.vertical ? "" : root.glyph + (root.countLabel ? " " + root.countLabel : "")
    labelVisible: !root.vertical
    hasVisualContent: true
    fixedHeight: root.vertical
      ? (root.countLabel ? 2 : 1) * Style.bar.iconSlot : -1
    tooltipText: root.serverCount > 0
      ? "Localhost · " + root.serverCount + " server" + (root.serverCount === 1 ? "" : "s")
      : "Localhost · no servers"
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) {
        root.radar.refresh()
        firewall.refresh()
      } else root.toggle()
    }

    Column {
      visible: root.vertical
      anchors.fill: parent

      OpticalGlyph {
        width: button.width
        height: Style.bar.iconSlot
        text: root.glyph
        fontFamily: button.fontFamily
        fontSize: Style.font.icon
        color: button.foreground
      }

      Text {
        visible: root.countLabel !== ""
        width: button.width
        height: Style.bar.iconSlot
        textFormat: Text.PlainText
        text: root.countLabel
        color: button.foreground
        font.family: button.fontFamily
        font.pixelSize: button.fontSize
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
      }
    }
  }

  KeyboardPanel {
    id: card
    anchorItem: button
    bar: root.bar
    owner: root
    focusTarget: panel.keyboardFocusTarget
    contentWidth: fittedContentWidth(panel.implicitWidth, Style.space(560))
    contentHeight: fittedContentHeight(panel.implicitHeight, Style.space(680))

    Internal.ServerPanel {
      id: panel
      anchors.fill: parent
      panelActive: card.open
      preferences: root.preferences
      onPreferencesRequested: function(changes) {
        root.savePreferences(Object.assign({}, root.settings, changes), "panel")
      }
      servers: root.radar?.servers || []
      systemCpu: root.radar?.systemCpu || ({})
      systemMemory: root.radar?.systemMemory || ({})
      notice: root.notice
      noticeUrgent: root.noticeUrgent
      failedRestart: root.radar?.failedRestart || null
      onOpenRestartLogRequested: function(path) { restartLogCheck.start(["test", "-r", path]) }
      onDismissRestartFailureRequested: root.radar.failedRestart = null
      scanError: root.radar?.scanError || ""
      warnings: root.radar?.warnings || []
      diagnostics: root.radar?.diagnostics || []
      includedPorts: root.includedPorts
      scanning: root.radar?.scanning || false
      firewallRules: firewall.managedRules
      firewallRulesUnreadable: firewall.rulesUnreadable
      firewallBusy: firewall.mutationBusy
      forceStopServerId: currentServer && root.radar && root.radar.forceStopSourceKeys[Sources.key(currentServer)]
        ? currentServer.serverId : ""

      onCloseRequested: root.close()
      onIncludePortRequested: function(port) { root.setPortIncluded(port, true) }
      onSkipPortRequested: function(port) { root.setPortIncluded(port, false) }
      onSkipServiceRequested: function(server) { root.setServiceSkipped(server.serviceKey, server.serviceName, server.cwd, true) }
      onRestoreServiceRequested: function(key, name) { root.setServiceSkipped(key, name, "", false) }
      onRefreshRequested: {
        root.radar.refresh()
        firewall.refresh()
      }
      onOpenRequested: function(server) { root.openServer(server) }
      onCopyRequested: function(server) { root.copyServer(server, false) }
      onCopyLanRequested: function(server) { root.copyServer(server, true) }
      onQrRequested: function(server) { root.openQr(server) }
      onTerminalRequested: function(server) {
        Quickshell.execDetached(["uwsm-app", "--", "xdg-terminal-exec", "--dir=" + server.cwd])
      }
      onProjectRequested: function(server) {
        Quickshell.execDetached(["omarchy-launch-editor", server.cwd])
      }
      onRestartRequested: function(server) { root.radar.restart(server) }
      onStopRequested: function(server) { root.radar.stop(server) }
      actionBusy: root.radar?.actionBusy || false
      stoppingProjectRoot: root.radar?.stoppingProjectRoot || ""
      onProjectStopRequested: function(projectRoot) {
        if (root.radar.stopProject(projectRoot))
          root.showNotice("Stopping all servers in " + Paths.basename(projectRoot) + "…", false)
      }
      onProjectStopCanceled: function(message) { root.showNotice(message, true) }
      onForceStopRequested: function(server) { root.radar.forceStop(server) }
      onFirewallAuthorizationConfirmed: function(server) {
        if (root.preferences.enableLanSharing && root.preferences.authorizeFirewallForQr) firewall.authorize(server)
        else firewall.cancelAuthorization()
      }
      onFirewallAuthorizationCanceled: firewall.cancelAuthorization()
      onFirewallRemovalConfirmed: function(rule) { firewall.remove(rule) }
    }
  }
}

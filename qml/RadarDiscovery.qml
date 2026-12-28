import QtQuick
import "Diagnostics.js" as Diagnostics
import "Discovery.js" as Discovery
import "Network.js" as Network
import "Ports.js" as Ports

Item {
  id: root
  visible: false

  property string source: "process"
  property bool discoveryEnabled: true
  property bool discoverProxySites: true
  property int intervalSec: 2
  property int currentUid: -1
  property string helperPath: ""
  property string ignoredPorts: ""
  property string alwaysIncludePorts: ""
  readonly property var ignored: Ports.parsePortSet(ignoredPorts)
  readonly property var alwaysInclude: Ports.parsePortSet(alwaysIncludePorts)
  property bool scanning: false
  property bool scanQueued: false
  property string queuedScanReason: ""
  property string scanReason: ""
  property string scanError: ""
  property var warnings: []
  property var diagnostics: []
  property var readyContexts: []
  property int listenerCount: 0
  property int candidateCount: 0
  property var probeCache: ({})
  property var pendingWarnings: []
  property var pendingDiagnostics: []
  property var pendingListeners: []
  property var pendingContexts: []
  property var pendingSchemes: ({})
  property var probeTransferMap: []
  property string inventorySignature: ""
  property var siteCache: ({})
  property var pendingProxyIds: []
  property int siteRetryOffset: 0

  signal resultsChanged()

  function addWarning(message) {
    var detail = String(message || "").trim()
    if (detail && pendingWarnings.indexOf(detail) === -1)
      pendingWarnings = pendingWarnings.concat([detail.slice(0, 220)])
  }

  function scan(reason) {
    if (!discoveryEnabled) return
    if (reason === "manual" || (reason === "action" && !queuedScanReason)) queuedScanReason = reason
    if (scanning || currentUid < 0) { scanQueued = true; return }
    scanQueued = false
    scanReason = queuedScanReason
    queuedScanReason = ""
    scanning = true
    pendingWarnings = []
    sourceProcess.start(source === "docker" ? ["python3", helperPath, "discover-docker"] : ["ss", "-H", "-ltnp"])
  }

  function resolveMetadata(raw) {
    if (!discoveryEnabled) { finishScan(); return }
    pendingListeners = source === "docker" ? [] : Discovery.parseSs(raw)
    var dockerResult = source === "docker" ? Discovery.classifyDockerPorts(raw, ignored, alwaysInclude)
      : { contexts: [], diagnostics: [], truncated: false }
    if (source === "docker") {
      let signature = dockerResult.runningIds.sort().join(",")
      if (signature !== inventorySignature) siteCache = {}
      inventorySignature = signature
    }
    pendingContexts = dockerResult.contexts
    pendingDiagnostics = dockerResult.diagnostics
    if (dockerResult.truncated) addWarning("Docker discovery is incomplete: published ports exceed the discovery limit")
    listenerCount = pendingListeners.length
    var processIds = new Set()
    var paths = new Set()
    for (let i = 0; i < pendingListeners.length; i++) {
      processIds.add(String(pendingListeners[i].pid))
    }
    for (let c = 0; c < pendingContexts.length; c++) {
      let path = pendingContexts[c].process.cwd
      if (path) paths.add(path)
    }
    if (!processIds.size && !paths.size) {
      applyMetadata({ processes: {}, projects: {} })
      return
    }
    metadataProcess.start([
      "python3", helperPath, "inspect", "--pids", Array.from(processIds).join(","),
      "--uid", String(currentUid), "--paths", JSON.stringify(Array.from(paths).slice(0, 256))
    ])
  }

  function applyMetadata(parsed) {
    if (source === "docker") {
      for (let i = 0; i < pendingContexts.length; i++) {
        let context = pendingContexts[i]
        context.process.project = (parsed.projects || {})[context.process.cwd] || {}
      }
    } else {
      let classified = Discovery.classifyListeners(pendingListeners, parsed.processes, ignored, alwaysInclude, readyContexts)
      pendingContexts = classified.contexts
      pendingDiagnostics = classified.diagnostics
    }
    candidateCount = pendingContexts.length
    if (source === "docker" && discoverProxySites) resolveProxySites()
    else prepareProbes()
  }

  function resolveProxySites() {
    var nextCache = {}
    var missing = new Set()
    var now = Date.now()
    for (let context of pendingContexts) {
      let id = context.containerId
      let previous = siteCache[id]
      if (previous) nextCache[id] = previous
      if (!previous || previous.expiresAt <= now || scanReason !== "") missing.add(id)
    }
    siteCache = nextCache
    var ids = Array.from(missing)
    if (ids.length > 1) {
      let shift = siteRetryOffset++ % ids.length
      ids = ids.slice(shift).concat(ids.slice(0, shift))
    }
    pendingProxyIds = ids
    if (pendingProxyIds.length)
      siteProcess.start(["python3", helperPath, "discover-sites", "--containers", pendingProxyIds.join(",")])
    else prepareProbes()
  }

  function cacheProxySites(raw) {
    var parsed = null
    try { parsed = JSON.parse(raw) } catch (exception) {}
    var nextCache = Object.assign({}, siteCache)
    for (let id of pendingProxyIds) {
      if (parsed && typeof parsed === "object" && Object.prototype.hasOwnProperty.call(parsed, id))
        nextCache[id] = { sites: parsed[id] || {}, expiresAt: Date.now() + 60000 }
      else if (nextCache[id]) {
        let links = {}
        for (let port in nextCache[id].sites)
          links[port] = nextCache[id].sites[port].map(function(site) { return site.host || site })
        nextCache[id] = { sites: links, expiresAt: 0 }
      }
    }
    siteCache = nextCache
    prepareProbes()
  }

  function prepareProbes() {
    if (source === "docker" && discoverProxySites) {
      let sites = {}
      for (let id in siteCache) sites[id] = siteCache[id].sites
      pendingContexts = pendingContexts.concat(Discovery.proxySiteContexts(pendingContexts, sites))
    }
    var plan = Discovery.probePlan(pendingContexts, probeCache, Date.now(), scanReason !== "")
    probeCache = plan.cache
    pendingSchemes = plan.schemes
    if (!plan.pending.length) { applyCandidates(); return }
    probeCandidates(plan.pending)
  }

  function probeCandidates(contexts) {
    runProbes(contexts.map(function(context) {
      return Discovery.firstProbe(context, probeCache[Discovery.probeCacheKey(context)], scanReason === "manual")
    }))
  }

  function runProbes(transfers) {
    var args = ["curl", "--disable", "--parallel", "--parallel-immediate"]
    for (let i = 0; i < transfers.length; i++) {
      let probe = transfers[i]
      if (i > 0) args.push("--next")
      args.push("--noproxy", "*", "--silent", "--show-error", "--insecure",
        "--connect-timeout", "0.3", "--max-time", "0.7", "--user-agent", "omarchy-localhost",
        "--output", "/dev/null", "--write-out", "%{urlnum}\\t%{http_code}\\n")
      if (probe.target === "*") args.push("--request", "OPTIONS", "--request-target", "*")
      else if (probe.target === "/") args.push("--head")
      if (probe.context.siteHost) {
        let listener = probe.context.listener
        let address = Network.urlHost(Network.probeHost(listener.addresses))
        args.push("--connect-to", probe.context.siteHost + ":" + listener.port + ":" + address + ":" + listener.port)
      }
      // Only the HTTP status matters, even if a health endpoint serves a large body.
      args.push("--max-filesize", "8192", "--url", Discovery.probeUrl(probe))
    }
    probeTransferMap = transfers
    probeProcess.start(args)
  }

  function finishProbes(raw) {
    var statuses = Discovery.probeStatuses(raw)
    var nextCache = Object.assign({}, probeCache)
    var now = Date.now()
    var retry = []
    for (let i = 0; i < probeTransferMap.length; i++) {
      let probe = probeTransferMap[i]
      let result = Discovery.probeResult(probe, statuses[i])
      let key = Discovery.probeCacheKey(probe.context)
      // Keep the confirmed protocol even if a later fallback command fails to start.
      if (Discovery.browserResponse(statuses[i])) pendingSchemes[Discovery.contextId(probe.context)] = probe.scheme
      if (result.retry && (!probe.context.parentId || discoverProxySites)) retry.push(result.retry)
      else if (result.scheme) {
        pendingSchemes[Discovery.contextId(probe.context)] = result.scheme
        nextCache[key] = Object.assign(result, { expiresAt: now + 60000 })
      }
      else {
        let attempts = Number((nextCache[key] && nextCache[key].attempts) || 0) + 1
        nextCache[key] = { scheme: "", attempts: attempts, expiresAt: now + (attempts === 1 ? 3000 : 15000) }
      }
    }
    probeCache = nextCache
    if (retry.length && discoveryEnabled) runProbes(retry)
    else applyCandidates()
  }

  function applyCandidates() {
    var ready = []
    var details = pendingDiagnostics.slice()
    var sitesByParent = {}
    for (let site of pendingContexts) {
      let scheme = discoverProxySites && site.parentId ? pendingSchemes[site.id] : ""
      if (!scheme) continue
      if (!sitesByParent[site.parentId]) sitesByParent[site.parentId] = []
      sitesByParent[site.parentId].push({ host: site.siteHost, url: Discovery.siteUrl(site, scheme), backend: site.backend })
    }
    var previousIds = new Set(readyContexts.map(function(entry) { return Discovery.contextId(entry.context) }))
    for (let i = 0; i < pendingContexts.length; i++) {
      let context = pendingContexts[i]
      if (context.parentId) continue
      let id = Discovery.contextId(context)
      let scheme = pendingSchemes[id] || ""
      context.sites = sitesByParent[id] || []
      context.probeTarget = probeCache[Discovery.probeCacheKey(context)]?.target || "/"
      if (scheme || context.sites.length || (context.process.cwdDeleted && previousIds.has(id)))
        ready.push({ context: context, scheme: scheme })
      else details.push({ port: context.listener.port, pid: context.listener.pid,
        process: String(context.listener.process || context.displayName || "unknown"),
        reason: Diagnostics.REASONS.noResponse })
    }
    readyContexts = discoveryEnabled ? ready : []
    diagnostics = discoveryEnabled ? details : []
    finishScan()
  }

  function finishScan() {
    if (!discoveryEnabled) {
      readyContexts = []
      diagnostics = []
      pendingWarnings = []
    }
    warnings = pendingWarnings
    scanning = false
    resultsChanged()
    if (scanQueued) { scanQueued = false; Qt.callLater(scan) }
  }

  onDiscoverProxySitesChanged: {
    if (!discoverProxySites) {
      siteCache = {}
      readyContexts = readyContexts.filter(entry => !!entry.scheme).map(function(entry) {
        return { scheme: entry.scheme, context: Object.assign({}, entry.context, { sites: [] }) }
      })
      resultsChanged()
    }
    scan()
  }
  onDiscoveryEnabledChanged: {
    if (discoveryEnabled) scan()
    else { readyContexts = []; diagnostics = []; warnings = []; resultsChanged() }
  }
  onIgnoredPortsChanged: scan()
  onAlwaysIncludePortsChanged: scan()

  Timer {
    interval: Math.max(1, root.intervalSec) * 1000
    running: root.discoveryEnabled && root.currentUid >= 0
    repeat: true
    onTriggered: if (!root.scanning) root.scan()
  }

  CommandProcess {
    id: sourceProcess
    onCompleted: function(exitCode) {
      if (exitCode !== 0) {
        root.readyContexts = []
        root.diagnostics = []
        root.listenerCount = 0
        root.candidateCount = 0
        if (root.source === "docker") {
          if (exitCode !== 127) root.addWarning(errorOutput || "Docker discovery is unavailable")
        } else root.scanError = errorOutput || "Could not scan local ports"
        root.finishScan()
      } else {
        root.scanError = ""
        if (root.source === "docker" && errorOutput) root.addWarning(errorOutput)
        root.resolveMetadata(output)
      }
    }
  }
  CommandProcess {
    id: metadataProcess
    onCompleted: function(exitCode) {
      if (!root.discoveryEnabled) { root.finishScan(); return }
      if (exitCode !== 0 && !output) root.addWarning(errorOutput || "Process metadata is unavailable")
      let parsed = Discovery.parseProcessPayload(output, root.currentUid)
      if (!parsed.ok) root.addWarning(parsed.error || errorOutput)
      root.applyMetadata(parsed)
    }
  }
  CommandProcess {
    id: siteProcess
    onCompleted: function(exitCode) {
      if (!root.discoveryEnabled) root.finishScan()
      else if (!root.discoverProxySites) root.prepareProbes()
      else root.cacheProxySites(exitCode === 0 ? output : "")
    }
  }
  CommandProcess {
    id: probeProcess
    onCompleted: function(exitCode, failedToStart) {
      if (failedToStart) {
        root.addWarning("Could not start HTTP probes")
        root.applyCandidates()
      } else root.finishProbes(output)
    }
  }
}

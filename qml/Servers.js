.import "Paths.js" as Paths
.import "Sources.js" as Sources
.import "Resources.js" as Resources
.import "Ports.js" as Ports

function matchesServerFilter(server, filterId) {
  var source = server || {}
  var selectedFilter = String(filterId || "all")
  if (selectedFilter === "dev") return Ports.isCommonDevPort(source.port || 0)
  if (selectedFilter === "lan") return source.lanAvailable === true
  if (selectedFilter === "docker") return String(source.source || "process") === "docker"
  return true
}

function normalizeServer(server) {
  var source = server || {}
  return {
    serverId: String(source.serverId || source.id || ""),
    name: String(source.name || "Development server"),
    framework: String(source.framework || "Dev server"),
    frameworkId: String(source.frameworkId || "server"),
    pid: Number(source.pid || 0),
    startTime: Number(source.startTime || 0),
    source: String(source.source || "process"),
    containerId: String(source.containerId || ""),
    dependencyStates: String(source.dependencyStates || ""),
    sites: source.sites || [],
    memoryOnly: source.memoryOnly === true,
    siteLink: source.siteLink === true,
    serviceKey: String(source.serviceKey || ""),
    serviceName: String(source.serviceName || ""),
    port: Number(source.port || 0),
    cwd: String(source.cwd || ""),
    cwdDeleted: source.cwdDeleted === true,
    localUrl: String(source.localUrl || ""),
    probeTarget: String(source.probeTarget || "/"),
    lanUrl: String(source.lanUrl || ""),
    lanInterface: String(source.lanInterface || ""),
    lanSubnet: String(source.lanSubnet || ""),
    lanAvailable: source.lanAvailable === true,
    restartAvailable: (!source.siteLink || (!!source.containerId && !source.memoryOnly)) && (source.source === "docker" || source.restartAvailable === true),
    restartReason: String(source.restartReason || "Restart command could not be verified"),
    hint: String(source.hint || ""),
    projectRoot: String(source.projectRoot || source.cwd || source.serverId || source.id || "Other servers"),
    projectPath: String(source.projectPath || ""),
    gitBranch: String(source.gitBranch || ""),
    gitCommonDir: String(source.gitCommonDir || ""),
    sampleTimes: source.sampleTimes || [],
    memoryBytes: Resources.validMemory(source.memoryBytes),
    memoryHistory: source.memoryHistory || [],
    cpuPercent: Resources.validCpu(source.cpuPercent),
    cpuHistory: source.cpuHistory || []
  }
}

function siteRows(server) {
  return (server.sites || []).map(function(site) {
    return {
      serverId: server.serverId + ":site:" + site.host,
      siteLink: true,
      name: site.backend?.name || site.host,
      projectPath: site.host,
      framework: site.backend ? "Docker" : "Proxy site",
      frameworkId: site.backend ? "docker" : "site",
      containerId: site.backend?.containerId || "",
      memoryOnly: site.backend?.memoryOnly === true,
      backendInProject: !site.backend?.memoryOnly && site.backend?.sameProject === true,
      sampleTimes: site.sampleTimes,
      memoryBytes: site.memoryBytes,
      memoryHistory: site.memoryHistory,
      cpuPercent: site.cpuPercent,
      cpuHistory: site.cpuHistory,
      source: server.source,
      projectRoot: server.projectRoot,
      gitBranch: server.gitBranch,
      gitCommonDir: server.gitCommonDir,
      port: server.port,
      localUrl: site.url
    }
  })
}

function targets(rows, projectOnly) {
  var result = rows.slice()
  for (var row of rows) {
    for (var site of siteRows(row)) {
      if (site.containerId && (!projectOnly || site.backendInProject)) result.push(site)
    }
  }
  return result
}

function countRows(rows) {
  var containers = new Set()
  var count = 0
  for (var row of rows) {
    if (row.siteLink) continue
    count++
    if (row.containerId) containers.add(row.containerId)
  }
  if (count === rows.length) return count
  for (var site of rows) {
    if (site.siteLink && site.containerId && !containers.has(site.containerId)) {
      containers.add(site.containerId)
      count++
    }
  }
  return count
}

function withResources(server, samples) {
  var row = Object.assign({}, server, samples[Sources.key(server)]?.metrics)
  if (server.sites.length) row.sites = server.sites.map(function(site) {
    if (!site.backend) return site
    return Object.assign({}, site, samples["docker:" + site.backend.containerId]?.metrics)
  })
  return row
}

function searchTerms(query) {
  return query.toLowerCase().match(/\S+/g) || []
}

function searchText(server) {
  return [server.name, server.framework, server.frameworkId, server.port,
    server.cwd, server.projectRoot, server.projectPath, server.gitBranch, server.localUrl, server.lanUrl, server.source, server.containerId]
    .join(" ").toLowerCase()
}

function matchesTerms(text, terms) {
  return terms.every(function(term) {
    // Keep "Project 3" distinct from every project listening on 3xxx.
    if (terms.length > 1 && /^\d+$/.test(term)) return (text.match(/\d+/g) || []).includes(term)
    return text.includes(term)
  })
}

function compareServers(left, right, grouped) {
  if (grouped && left.projectRoot !== right.projectRoot) {
    var group = Paths.basename(left.projectRoot).localeCompare(Paths.basename(right.projectRoot))
      || left.projectRoot.localeCompare(right.projectRoot)
    if (group) return group
  }
  return left.port - right.port || left.name.localeCompare(right.name) || left.serverId.localeCompare(right.serverId)
}

function projectContext(projectTargets) {
  var roots = new Map()
  var targetsByRoot = new Map()
  for (var row of projectTargets) {
    if (!targetsByRoot.has(row.projectRoot)) targetsByRoot.set(row.projectRoot, new Set())
    targetsByRoot.get(row.projectRoot).add(Sources.key(row))
    if (!row.gitCommonDir) continue
    if (!roots.has(row.gitCommonDir)) roots.set(row.gitCommonDir, new Set())
    roots.get(row.gitCommonDir).add(row.projectRoot)
  }
  return { roots: roots, targetsByRoot: targetsByRoot }
}

function groupsFor(servers, context) {
  var roots = context.roots
  var targetsByRoot = context.targetsByRoot
  var groups = Object.create(null)
  var rowsByRoot = new Map()
  for (var i = 0; i < servers.length; i++) {
    var server = servers[i]
    var key = server.projectRoot
    if (!groups[key]) {
      var name = server.source === "docker" && key === "docker:" + server.containerId
        ? server.name : (Paths.basename(key).replace(/^compose:/, "") || key)
      groups[key] = { name: server.cwdDeleted ? name + " (deleted working directory)" : name, branch: "", count: 0,
        stopCount: targetsByRoot.get(key).size }
      rowsByRoot.set(key, [])
    }
    if (server.gitBranch && roots.has(server.gitCommonDir) && roots.get(server.gitCommonDir).size > 1)
      groups[key].branch = server.gitBranch
    rowsByRoot.get(key).push(server)
  }
  for (var [root, rows] of rowsByRoot) groups[root].count = countRows(rows)
  return groups
}

function panelSnapshot(servers) {
  var resources = servers.slice()
  var projectTargets = servers.slice()
  var entries = servers.map(function(server) {
    var links = siteRows(server).map(function(site) {
      if (site.containerId) {
        resources.push(site)
        if (site.backendInProject) projectTargets.push(site)
      }
      return { row: normalizeServer(site), text: searchText(site) + " " + [server.cwd, server.projectPath].join(" ").toLowerCase() }
    })
    return { row: server, text: searchText(server), links: links }
  })
  var context = projectContext(projectTargets)
  return { entries: entries, resources: resources, context: context,
    groups: groupsFor(resources, context), count: countRows(resources) }
}

function filterPanel(snapshot, query, filterId, grouped) {
  var terms = searchTerms(query)
  var rows = []
  var firstMatch = -1
  if (snapshot.grouped !== grouped) {
    snapshot.entries.sort(function(a, b) { return compareServers(a.row, b.row, grouped) })
    snapshot.grouped = grouped
  }
  for (var entry of snapshot.entries) {
    if (!matchesServerFilter(entry.row, filterId)) continue
    var matches = !terms.length || matchesTerms(entry.text, terms)
    var start = rows.length
    if (matches) rows.push(entry.row)
    for (var link of entry.links) {
      if (!matchesServerFilter(link.row, filterId) || (!matches && !matchesTerms(link.text, terms))) continue
      if (rows.length === start) rows.push(entry.row)
      rows.push(link.row)
    }
    // A non-matching proxy is context for its children, never the default target.
    if (firstMatch < 0 && rows.length > start) firstMatch = matches ? start : start + 1
  }
  var all = !terms.length && filterId === "all"
  return { rows: rows, firstMatch: firstMatch, groups: all ? snapshot.groups : groupsFor(rows, snapshot.context),
    count: all ? snapshot.count : countRows(rows) }
}

function colorFor(key, hue) {
  var hash = 2166136261
  var value = String(key || "")
  for (var i = 0; i < value.length; i++) hash = Math.imul(hash ^ value.charCodeAt(i), 16777619) >>> 0
  return Qt.hsla(((hue < 0 ? 0.48 : hue) + (hash % 360) / 360) % 1, 0.52, 0.68, 1)
}

function key(row) {
  return row.source === "docker"
    ? (row.containerId ? "docker:" + row.containerId : "server:" + row.serverId)
    : (row.pid > 0 && row.startTime > 0
      ? "process:" + row.pid + ":" + row.startTime : "server:" + row.serverId)
}

// A process can listen on several ports and a container can back multiple sites.
function totalsByProject(servers, readValue) {
  var seen = new Set()
  var projects = new Map()
  var total = 0
  var measured = 0
  var unmeasured = 0
  for (var row of servers) {
    var source = key(row)
    if (seen.has(source)) continue
    seen.add(source)
    var value = readValue(row)
    if (value < 0) {
      unmeasured++
      continue
    }
    measured++
    total += value
    var root = row.projectRoot || row.cwd || row.serverId || source
    projects.set(root, (projects.get(root) || 0) + value)
  }
  return { projects: projects, total: total, measured: measured, unmeasured: unmeasured }
}

function belongsTo(key, source) {
  return key.indexOf(source + ":") === 0
}

function savedServices(value) {
  var rules = Object.create(null)
  for (var key of Object.keys(value || {})) {
    var rule = value[key]
    if (/^(native|compose):/.test(key) && rule && typeof rule.name === "string" && rule.name)
      rules[key] = { name: rule.name, cwd: String(rule.cwd || "") }
  }
  return rules
}

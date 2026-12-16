.import "Sources.js" as Sources

var HISTORY_LIMIT = 30

function validMemory(value) {
  if (value === undefined || value === null || value === "") return -1
  var bytes = Number(value)
  return Number.isFinite(bytes) && bytes >= 0 ? Math.round(bytes) : -1
}

function normalizeSystemMemory(value) {
  var total = validMemory(value && value.totalBytes)
  var available = validMemory(value && value.availableBytes)
  if (total <= 0 || available < 0 || available > total)
    return { totalBytes: -1, availableBytes: -1 }
  return { totalBytes: total, availableBytes: available }
}

function formatMemory(value) {
  var bytes = validMemory(value)
  if (bytes < 0) return "—"
  var mib = bytes / 1048576
  if (mib >= 1024) return (mib / 1024).toFixed(2) + " GiB"
  if (mib >= 10) return Math.round(mib) + " MiB"
  return mib.toFixed(1) + " MiB"
}

function memoryBreakdown(servers, systemMemory) {
  var system = normalizeSystemMemory(systemMemory)
  var totals = Sources.totalsByProject(servers, function(row) { return validMemory(row.memoryBytes) })
  var total = totals.total
  var used = system.totalBytes < 0 ? -1 : system.totalBytes - system.availableBytes
  var shownServers = used < 0 ? 0 : Math.min(total, used)
  var scale = total > 0 ? shownServers / total : 0
  var segments = []
  for (var [root, bytes] of totals.projects) segments.push({ key: root, bytes: bytes, barBytes: bytes * scale })
  return {
    totalBytes: system.totalBytes,
    availableBytes: system.availableBytes,
    serverBytes: total,
    otherBytes: used < 0 ? -1 : used - shownServers,
    measured: totals.measured,
    unmeasured: totals.unmeasured,
    projects: segments
  }
}

function validCpu(value) {
  return Number.isFinite(value) && value >= 0 ? value : -1
}

function formatCpu(value) {
  if (validCpu(value) < 0) return "— CPU"
  return value.toFixed(value < 100 ? 1 : 0) + "% CPU"
}

function formatMachinePercent(value) {
  return validCpu(value) < 0 ? "—" : value.toFixed(1) + "%"
}

function systemCpuSample(current, previous) {
  if (!current || !Number.isSafeInteger(current.cores) || current.cores <= 0
      || !Number.isSafeInteger(current.totalTicks) || !Number.isSafeInteger(current.idleTicks)
      || current.idleTicks < 0 || current.idleTicks > current.totalTicks) return {}
  var percent = -1
  if (previous && previous.cores === current.cores) {
    var total = current.totalTicks - previous.totalTicks
    var idle = current.idleTicks - previous.idleTicks
    if (total > 0 && idle >= 0 && idle <= total) percent = 100 * (total - idle) / total
  }
  return { cores: current.cores, totalTicks: current.totalTicks, idleTicks: current.idleTicks, percent: percent }
}

function cpuBreakdown(servers, system) {
  var cores = system.cores
  var known = Number.isInteger(cores) && cores > 0
  var used = known && system.percent <= 100 ? validCpu(system.percent) : -1
  var totals = Sources.totalsByProject(servers, function(row) { return validCpu(row.cpuPercent) })
  var serversPercent = known && totals.measured ? Math.min(100, totals.total / cores) : -1
  // Docker and native samples cover different intervals. Fit the colored
  // segments within the measured busy time without changing the readings.
  var scale = used > 0 && totals.total > 0 ? Math.min(1 / cores, used / totals.total) : 0
  var projects = []
  for (var [key, percent] of totals.projects) {
    projects.push({ key: key, percent: known ? percent / cores : -1, barPercent: percent * scale })
  }
  return {
    projects: projects, serverPercent: serversPercent, systemPercent: used,
    otherPercent: used < 0 ? -1 : Math.max(0, used - Math.max(0, serversPercent)),
    idlePercent: used < 0 ? -1 : 100 - used
  }
}

// One fully occupied core is 100%, matching Docker's CPUPerc.
function processCpu(current, previous) {
  if (!previous || validCpu(previous.cpuSeconds) < 0 || validCpu(previous.sampledAt) < 0
      || validCpu(current.cpuSeconds) < previous.cpuSeconds || validCpu(current.sampledAt) <= previous.sampledAt)
    return -1
  var percent = 100 * (current.cpuSeconds - previous.cpuSeconds) / (current.sampledAt - previous.sampledAt)
  return validCpu(Math.round(percent * 100) / 100)
}

function appendSample(history, value) {
  return value < 0 ? [] : (history || []).concat([value]).slice(-HISTORY_LIMIT)
}

// Both metrics end at the same reading, but either history can restart independently.
function historyTimes(times, count) {
  return count && times && times.length >= count ? times.slice(-count) : []
}

function elapsedLabel(times) {
  if (times.length < 2) return ""
  var seconds = Math.round(times[times.length - 1] - times[0])
  if (seconds < 1) return " · <1s"
  if (seconds < 60) return " · " + seconds + "s"
  return " · " + Math.floor(seconds / 60) + "m " + (seconds % 60) + "s"
}

function sample(reading, previous, cpuPercent) {
  var bytes = validMemory(reading.memoryBytes)
  var times = previous?.metrics.sampleTimes || []
  var at = validCpu(reading.sampledAt)
  if (times.length && at <= times[times.length - 1]) times = []
  return {
    cpuSeconds: reading.cpuSeconds, sampledAt: reading.sampledAt,
    metrics: {
      sampleTimes: appendSample(times, at),
      memoryBytes: bytes, memoryHistory: appendSample(previous?.metrics.memoryHistory, bytes),
      cpuPercent: cpuPercent, cpuHistory: appendSample(previous?.metrics.cpuHistory, cpuPercent)
    }
  }
}

function parseResourcePayload(raw, currentUid, previous) {
  var payload
  try { payload = JSON.parse(String(raw || "")) } catch (exception) { return { ok: false } }
  if (!payload || payload.ok !== true) return { ok: false }
  var samples = {}
  for (let process of Array.isArray(payload.processes) ? payload.processes : []) {
    if (!process || process.uid !== currentUid || !Number.isInteger(process.pid) || process.pid <= 1
        || !Number.isInteger(process.startTime) || process.startTime <= 0) continue
    let key = Sources.key(process)
    samples[key] = sample(process, previous[key], processCpu(process, previous[key]))
  }
  var containers = payload.containers || {}
  for (let id in containers) {
    let reading = containers[id]
    if (!/^[0-9a-f]{12,64}$/.test(id) || !reading) continue
    let key = Sources.key({ source: "docker", containerId: id })
    samples[key] = sample(reading, previous[key], validCpu(reading.cpuPercent))
  }
  return { ok: true, samples: samples, systemCpu: payload.systemCpu, systemMemory: normalizeSystemMemory(payload.systemMemory) }
}

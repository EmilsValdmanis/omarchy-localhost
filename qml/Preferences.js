// Only preferences exposed in the panel belong to Reset. Keep port rules,
// skipped services and the manually selected network interface intact.
var defaults = {
  showCountBadge: true,
  showWhenEmpty: false,
  groupByProject: true,
  showCpuOverview: true,
  showMemoryOverview: true,
  showCpuValue: true,
  showMemoryValue: true,
  showCpuChart: true,
  showMemoryChart: true,
  includeDocker: true,
  discoverProxySites: true,
  refreshIntervalSec: 2,
  enableLanSharing: true,
  authorizeFirewallForQr: true
}

function read(settings) {
  var result = {}
  for (let key in defaults) {
    let value = settings?.[key]
    result[key] = typeof value === typeof defaults[key] ? value : defaults[key]
  }
  result.refreshIntervalSec = Math.max(1, Math.min(30, Math.round(result.refreshIntervalSec)))
  return result
}

function needsResources(options) {
  return options.showCpuOverview || options.showMemoryOverview || options.showCpuValue
    || options.showMemoryValue || options.showCpuChart || options.showMemoryChart
}

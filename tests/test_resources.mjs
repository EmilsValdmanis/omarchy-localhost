import assert from "node:assert/strict"
import test from "node:test"
import { loadQmlJs, plain } from "./support/qml_js.mjs"

const Resources = loadQmlJs("Resources.js")

test("RAM formatting and totals count shared processes and containers once", () => {
  assert.equal(Resources.formatMemory(-1), "—")
  assert.equal(Resources.formatMemory(0), "0.0 MiB")
  assert.equal(Resources.formatMemory(104857600), "100 MiB")
  assert.equal(Resources.formatMemory(1073741824), "1.00 GiB")
  const result = Resources.memoryBreakdown([
    { source: "process", pid: 10, startTime: 20, memoryBytes: 104857600 },
    { source: "process", pid: 10, startTime: 20, memoryBytes: 104857600 },
    { source: "docker", containerId: "abc", memoryBytes: 52428800 },
    { source: "docker", containerId: "abc", memoryBytes: 52428800 },
    { source: "process", pid: 11, startTime: 30, memoryBytes: -1 },
    { serverId: "preview-a", source: "process", pid: 0, memoryBytes: 0 },
    { serverId: "preview-b", source: "process", pid: 0, memoryBytes: 0 },
  ])
  assert.equal(result.serverBytes, 157286400)
  assert.equal(result.measured, 4)
  assert.equal(result.unmeasured, 1)
})

test("system RAM breakdown groups measured sources by project and separates them from other usage and available RAM", () => {
  const mib = 1048576
  const servers = [
    { serverId: "web-a", projectRoot: "/work/shop", name: "Web", port: 3000, source: "process", pid: 10, startTime: 20, memoryBytes: 200 * mib },
    { serverId: "web-b", projectRoot: "/work/shop", name: "Web", port: 3001, source: "process", pid: 10, startTime: 20, memoryBytes: 200 * mib },
    { serverId: "api", projectRoot: "/work/shop", name: "API", port: 8000, source: "process", pid: 11, startTime: 21, memoryBytes: 100 * mib },
    { source: "docker", containerId: "redis", projectRoot: "/side/shop", memoryBytes: 50 * mib },
    { serverId: "unknown", name: "Unknown", port: 9000, source: "docker", containerId: "abc", memoryBytes: -1 },
  ]
  const result = plain(Resources.memoryBreakdown(servers, { totalBytes: 1000 * mib, availableBytes: 250 * mib }))
  assert.equal(result.totalBytes, 1000 * mib)
  assert.equal(result.serverBytes, 350 * mib)
  assert.equal(result.otherBytes, 400 * mib)
  assert.equal(result.availableBytes, 250 * mib)
  assert.equal(result.measured, 3)
  assert.equal(result.unmeasured, 1)
  assert.deepEqual(result.projects, [
    { key: "/work/shop", bytes: 300 * mib, barBytes: 300 * mib },
    { key: "/side/shop", bytes: 50 * mib, barBytes: 50 * mib },
  ])
  assert.equal(result.projects.reduce((sum, project) => sum + project.barBytes, 0)
    + result.otherBytes + result.availableBytes, result.totalBytes)

  const clamped = plain(Resources.memoryBreakdown(servers, { totalBytes: 400 * mib, availableBytes: 200 * mib }))
  assert.equal(clamped.otherBytes, 0)
  assert.ok(Math.abs(clamped.projects.reduce((sum, project) => sum + project.barBytes, 0)
    - 200 * mib) < 1)
  assert.deepEqual(plain(Resources.normalizeSystemMemory({ totalBytes: 10, availableBytes: 11 })),
    { totalBytes: -1, availableBytes: -1 })
})

test("resource payloads keep process identity and reject other users", () => {
  const raw = JSON.stringify({ ok: true, processes: [
    { pid: 100, uid: 1000, startTime: 10, memoryBytes: 1048576 },
    { pid: 100, uid: 1000, startTime: 11, memoryBytes: 2097152 },
    { pid: 101, uid: 0, startTime: 12, memoryBytes: 100 },
    { pid: 102, uid: 1000, startTime: 0, memoryBytes: 100 },
  ], containers: { abc123def456: { memoryBytes: 3145728 }, invalid: { memoryBytes: 400 } }, systemMemory: { totalBytes: 1000, availableBytes: 400 } })
  const parsed = Resources.parseResourcePayload(raw, 1000, {})
  assert.equal(parsed.ok, true)
  assert.deepEqual(Object.fromEntries(Object.entries(parsed.samples).map(([key, sample]) => [key, sample.metrics.memoryBytes])),
    { "process:100:10": 1048576, "process:100:11": 2097152, "docker:abc123def456": 3145728 })
  assert.deepEqual(plain(parsed.systemMemory), { totalBytes: 1000, availableBytes: 400 })
  assert.equal(Resources.parseResourcePayload("invalid", 1000, {}).ok, false)
})

test("native CPU uses elapsed time per process identity and discards invalid intervals", () => {
  const key = "process:100:10"
  function read(previous, cpuSeconds, sampledAt, startTime = 10) {
    const raw = JSON.stringify({ ok: true, processes: [
      { pid: 100, uid: 1000, startTime, memoryBytes: 100, cpuSeconds, sampledAt },
    ] })
    return Resources.parseResourcePayload(raw, 1000, previous).samples
  }
  const first = read({}, 42, 100)
  assert.equal(first[key].metrics.cpuPercent, -1)
  const second = read(first, 44.5, 102)
  assert.equal(second[key].metrics.cpuPercent, 125)
  const idle = read(second, 44.5, 117)
  assert.deepEqual(plain(idle[key].metrics.cpuHistory), [125, 0])
  assert.equal(read(idle, 44.51, 119)[key].metrics.cpuPercent, 0.5)
  assert.equal(read(idle, 50, 119, 11)["process:100:11"].metrics.cpuPercent, -1)
  for (const [seconds, at] of [[45, 117], [46, 116], [0, 120], [null, 119], [47, null]]) {
    const sample = read(idle, seconds, at)[key].metrics
    assert.equal(sample.cpuPercent, -1)
    assert.deepEqual(plain(sample.cpuHistory), [])
    assert.equal(sample.memoryHistory.length, 4)
  }
})

test("container CPU retains fractional samples, limits history and fails independently of RAM", () => {
  const key = "docker:abc123def456"
  let samples = {}
  function read(cpuPercent, memoryBytes) {
    const raw = JSON.stringify({ ok: true, containers: { abc123def456: { cpuPercent, memoryBytes } } })
    samples = Resources.parseResourcePayload(raw, 1000, samples).samples
    return samples[key].metrics
  }
  for (let i = 0; i < 32; i++) read(i + 0.25, 100)
  const sample = read(101.25, -1)
  assert.equal(sample.cpuHistory.length, 30)
  assert.equal(sample.cpuHistory[0], 3.25)
  assert.equal(sample.cpuPercent, 101.25)
  assert.deepEqual(plain(sample.memoryHistory), [])
  assert.deepEqual(plain(read(null, 42)), { cpuPercent: -1, cpuHistory: [], memoryBytes: 42, memoryHistory: [42], sampleTimes: [] })
  assert.equal(Resources.formatCpu(-1), "— CPU")
  assert.equal(Resources.formatCpu(0), "0.0% CPU")
  assert.equal(Resources.formatCpu(22.53), "22.5% CPU")
  assert.equal(Resources.formatCpu(125.1), "125% CPU")
})

test("system CPU uses changes in busy and idle ticks and resets across invalid samples", () => {
  const first = Resources.systemCpuSample({ cores: 4, totalTicks: 1000, idleTicks: 200 })
  assert.equal(first.percent, -1)
  const second = Resources.systemCpuSample({ cores: 4, totalTicks: 1400, idleTicks: 500 }, first)
  assert.equal(second.percent, 25)
  assert.equal(Resources.systemCpuSample({ cores: 4, totalTicks: 1500, idleTicks: 600 }, second).percent, 0)
  assert.equal(Resources.systemCpuSample({ cores: 4, totalTicks: 1500, idleTicks: 500 }, second).percent, 100)
  for (const [cores, totalTicks, idleTicks] of [[4, 1400, 500], [4, 1300, 500], [4, 1500, 450], [4, 1500, 650], [8, 1500, 550]])
    assert.equal(Resources.systemCpuSample({ cores, totalTicks, idleTicks }, second).percent, -1)
  assert.deepEqual(plain(Resources.systemCpuSample({ cores: 4, totalTicks: 10, idleTicks: 11 }, second)), {})
  assert.deepEqual(plain(Resources.systemCpuSample(undefined, second)), {})
})

test("CPU overview uses machine capacity, groups projects and counts aliases once", () => {
  const web = { pid: 10, startTime: 20, projectRoot: "/web", cpuPercent: 100 }
  const api = { source: "docker", containerId: "abc", projectRoot: "/api", cpuPercent: 45 }
  const rows = [web, web, api, { ...api, siteLink: true }, { ...web, pid: 11, cpuPercent: 15 },
    { ...web, pid: 12, cpuPercent: -1 }]
  const stats = plain(Resources.cpuBreakdown(rows, { cores: 4, percent: 60 }))
  assert.equal(stats.serverPercent, 40)
  assert.equal(stats.systemPercent, 60)
  assert.equal(stats.otherPercent, 20)
  assert.equal(stats.idlePercent, 40)
  assert.deepEqual(stats.projects, [
    { key: "/web", percent: 28.75, barPercent: 28.75 },
    { key: "/api", percent: 11.25, barPercent: 11.25 },
  ])
  const skew = Resources.cpuBreakdown(rows, { cores: 4, percent: 20 })
  assert.equal(skew.serverPercent, 40)
  assert.equal(skew.otherPercent, 0)
  assert.equal(skew.projects.reduce((sum, project) => sum + project.barPercent, 0) + skew.idlePercent, 100)
  assert.equal(Resources.cpuBreakdown(rows, {}).serverPercent, -1)
  assert.equal(Resources.cpuBreakdown([], { cores: 4, percent: 15 }).otherPercent, 15)
  assert.equal(Resources.cpuBreakdown([{ ...web, cpuPercent: 0 }], { cores: 4, percent: 0 }).serverPercent, 0)
})

test("monotonic history spans panel cadence changes and independently missing metrics", () => {
  let prev = {}
  function read(sampledAt, cpuPercent = 15) {
    const raw = JSON.stringify({ ok: true, containers: { abc123def456: { sampledAt, cpuPercent, memoryBytes: 1 } } })
    prev = Resources.parseResourcePayload(raw, 1000, prev).samples
    return prev["docker:abc123def456"].metrics
  }
  read(2)
  read(32, -1)
  read(62)
  const metrics = read(70)
  assert.deepEqual(plain(metrics.sampleTimes), [2, 32, 62, 70])
  const cpu = Resources.historyTimes(metrics.sampleTimes, metrics.cpuHistory.length)
  assert.deepEqual(plain(cpu), [62, 70])
  assert.equal(Resources.elapsedLabel(cpu), " · 8s")
  assert.equal(Resources.elapsedLabel(metrics.sampleTimes), " · 1m 8s")
  for (let i = 71; i < 110; i++) read(i)
  assert.equal(read(110).sampleTimes.length, 30)
  assert.deepEqual(plain(read(1).sampleTimes), [1])
})

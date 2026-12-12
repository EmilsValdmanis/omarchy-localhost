import assert from "node:assert/strict"
import test from "node:test"
import { listModel, loadQmlJs, plain } from "./support/qml_js.mjs"

const Servers = loadQmlJs("Servers.js")

test("matches the global server filters", () => {
  const commonDev = { port: 5173, source: "process", lanAvailable: false }
  const unusualLan = { port: 4567, source: "process", lanAvailable: true }
  const docker = { port: 9000, source: "docker", lanAvailable: true }

  assert.equal(Servers.matchesServerFilter(commonDev, "all"), true)
  assert.equal(Servers.matchesServerFilter(commonDev, "dev"), true)
  assert.equal(Servers.matchesServerFilter(unusualLan, "dev"), false)
  assert.equal(Servers.matchesServerFilter(unusualLan, "lan"), true)
  assert.equal(Servers.matchesServerFilter(commonDev, "lan"), false)
  assert.equal(Servers.matchesServerFilter(docker, "docker"), true)
  assert.equal(Servers.matchesServerFilter(commonDev, "docker"), false)
  assert.equal(Servers.matchesServerFilter(commonDev, "unknown"), true)
})

test("normalizes servers from discovery and model rows", () => {
  const fromDiscovery = Servers.normalizeServer({
    id: "410:991:5173",
    name: "app",
    framework: "Vite",
    frameworkId: "vite",
    pid: 410,
    startTime: 991,
    port: 5173,
    cwd: "/work/app",
    localUrl: "http://localhost:5173",
    probeTarget: "/health",
    lanUrl: "http://192.168.0.119:5173",
    lanAvailable: true,
  })
  assert.deepEqual(plain(fromDiscovery), {
    serverId: "410:991:5173",
    name: "app",
    framework: "Vite",
    frameworkId: "vite",
    pid: 410,
    startTime: 991,
    source: "process",
    containerId: "",
    dependencyStates: "",
    sitesJson: "[]",
    siteLink: false,
    memoryOnly: false,
    serviceKey: "",
    serviceName: "",
    port: 5173,
    cwd: "/work/app",
    cwdDeleted: false,
    localUrl: "http://localhost:5173",
    probeTarget: "/health",
    lanUrl: "http://192.168.0.119:5173",
    lanAvailable: true,
    lanHost: "",
    lanInterface: "",
    lanSubnet: "",
    restartAvailable: false,
    restartReason: "Restart command could not be verified",
    hint: "",
    projectRoot: "/work/app",
    projectPath: "",
    gitBranch: "",
    gitCommonDir: "",
    memoryBytes: -1,
    memoryHistoryJson: "[]",
  })

  const fromModelRow = Servers.normalizeServer({ serverId: "docker:x:8000", port: "8000" })
  assert.equal(fromModelRow.serverId, "docker:x:8000")
  assert.equal(fromModelRow.port, 8000)
  assert.equal(fromModelRow.name, "Development server")

  assert.deepEqual(plain(Servers.normalizeServer(null)), {
    serverId: "",
    name: "Development server",
    framework: "Dev server",
    frameworkId: "server",
    pid: 0,
    startTime: 0,
    source: "process",
    containerId: "",
    dependencyStates: "",
    sitesJson: "[]",
    siteLink: false,
    memoryOnly: false,
    serviceKey: "",
    serviceName: "",
    port: 0,
    cwd: "",
    cwdDeleted: false,
    localUrl: "",
    probeTarget: "/",
    lanUrl: "",
    lanAvailable: false,
    lanHost: "",
    lanInterface: "",
    lanSubnet: "",
    restartAvailable: false,
    restartReason: "Restart command could not be verified",
    hint: "",
    projectRoot: "Other servers",
    projectPath: "",
    gitBranch: "",
    gitCommonDir: "",
    memoryBytes: -1,
    memoryHistoryJson: "[]",
  })
})

test("renames and LAN availability changes invalidate server rows", () => {
  const base = Servers.normalizeServer({ id: "a", name: "app", lanAvailable: false })
  const same = Servers.normalizeServer({ id: "a", name: "app", lanAvailable: false })
  const renamed = Object.assign({}, base, { name: "renamed" })
  const lanChanged = Object.assign({}, base, { lanAvailable: true })

  assert.equal(Servers.serversEqual(base, same), true)
  assert.equal(Servers.serversEqual(base, renamed), false)
  assert.equal(Servers.serversEqual(base, lanChanged), false)
})

test("search composes with port filters across names, paths, ports and containers", () => {
  const server = Servers.normalizeServer({ name: "Storefront", port: 5173, cwd: "/src/shop", source: "docker", containerId: "abc123" })
  for (const query of ["store", "5173", "/src", "abc123", "docker"])
    assert.equal(Servers.matchesSearch(server, query, "docker"), true)
  assert.equal(Servers.matchesSearch(server, "missing", "all"), false)
  assert.equal(Servers.matchesSearch(server, "store", "lan"), false)
})

test("search combines terms across fields in any order and respects the active filter", () => {
  const server = Servers.normalizeServer({ name: "web", framework: "Vite", port: 3002,
    projectRoot: "/work/atlas", gitBranch: "checkout-redesign", localUrl: "http://localhost:3002" })
  for (const query of ["atlas web", "  WEB   Checkout ", "3002 vite", "web :3002", "web atlas checkout 3002", "300", " "])
    assert.equal(Servers.matchesSearch(server, query, "all"), true, query)
  for (const query of ["api checkout", "web 3003", "atlas 3", "main web"])
    assert.equal(Servers.matchesSearch(server, query, "all"), false, query)
  assert.equal(Servers.matchesSearch(server, "web atlas", "docker"), false)
})

test("project grouping is stable, searchable and distinguishes repositories with the same name", () => {
  const rows = [
    { serverId: "web", name: "web", projectRoot: "/work/atlas", projectPath: "apps/web", port: 3000 },
    { serverId: "other", name: "web", projectRoot: "/other/atlas", port: 4000 },
    { serverId: "api", name: "api", projectRoot: "/work/atlas", projectPath: "apps/api", port: 8000 },
  ].map(row => plain(Servers.normalizeServer(row)))
  assert.deepEqual(rows.slice().sort((a, b) => Servers.compareServers(a, b, true)).map(row => row.serverId), ["other", "web", "api"])
  assert.deepEqual(rows.slice().sort((a, b) => Servers.compareServers(a, b, false)).map(row => row.serverId), ["web", "other", "api"])
  assert.deepEqual(plain(Servers.projectGroups(rows)), {
    "/work/atlas": { name: "atlas", branch: "", count: 2, stopCount: 2 },
    "/other/atlas": { name: "atlas", branch: "", count: 1, stopCount: 1 },
  })
  assert.equal(Servers.matchesSearch(rows[0], "atlas", "all"), true)
  assert.equal(Servers.matchesSearch(rows[2], "apps/api", "all"), true)
  const changed = { ...rows[0], projectRoot: "/work/another" }
  assert.equal(Servers.serversEqual(rows[0], changed), false)
})

test("standalone Docker project uses its container name and stable ID", () => {
  const row = Servers.normalizeServer({ source: "docker", containerId: "123abc",
    projectRoot: "docker:123abc", name: "storybook" })
  assert.equal(Servers.projectGroups([row])[row.projectRoot].name, "storybook")
})

test("branch labels use active worktrees of the same repository even while filtering", () => {
  const main = Servers.normalizeServer({ projectRoot: "/work/shop", gitCommonDir: "/work/shop/.git", gitBranch: "main" })
  const checkout = { ...main, projectRoot: "/trees/shop", gitBranch: "feature/Checkout" }
  const clone = { ...main, projectRoot: "/clone/shop", gitCommonDir: "/clone/shop/.git" }
  const detached = { ...checkout, gitBranch: "" }
  assert.equal(Servers.projectGroups([main, main, clone])[main.projectRoot].branch, "")
  assert.equal(Servers.projectGroups([main, detached])[detached.projectRoot].branch, "")
  assert.equal(Servers.projectGroups([checkout], [main, checkout])[checkout.projectRoot].branch, "feature/Checkout")
  assert.equal(Servers.matchesSearch(checkout, "feature/check", "all"), true)
  assert.equal(Servers.matchesSearch(main, "feature/check", "all"), false)
})

test("panel filters reuse one snapshot without retaining live model rows", () => {
  const model = listModel([
    { serverId: "api", name: "API", projectRoot: "/work/shop", port: 4000, gitBranch: "main" },
    { serverId: "web", name: "Web", projectRoot: "/work/store", port: 3000, gitBranch: "feature" },
  ].map(row => plain(Servers.normalizeServer({ ...row, gitCommonDir: "/shared/.git", memoryHistory: [5, 6] }))))
  const snapshot = Servers.panelSnapshot(model)
  assert.equal(model.reads, 2)
  model.rows[1].name = "Renamed"
  const flat = Servers.filterPanel(snapshot, "", "all", false)
  const grouped = Servers.filterPanel(snapshot, "", "all", true)
  const match = Servers.filterPanel(snapshot, "feature web", "all", true)
  assert.equal(flat.rows[0].name, "Web")
  assert.equal(flat.rows[0], grouped.rows[1])
  assert.equal(flat.rows[0], match.rows[0])
  assert.equal(match.rows[0].memoryHistoryJson, "[5,6]")
  assert.equal(match.groups["/work/store"].branch, "feature")
  assert.equal(model.reads, 2)
  assert.equal(Servers.filterPanel(Servers.panelSnapshot(model), "feature web", "all", true).count, 0)
})

test("site filtering keeps parent context and distinguishes resource and stop targets", () => {
  const sites = [
    { host: "web.localhost", url: "http://web.localhost", backend: { containerId: "aaa", sameProject: true } },
    { host: "api.localhost", url: "http://api.localhost", backend: { containerId: "bbb", memoryOnly: true } },
  ]
  const proxy = Servers.normalizeServer({ serverId: "proxy", name: "Caddy", source: "docker",
    containerId: "ccc", projectRoot: "/work/shop", sitesJson: JSON.stringify(sites), port: 80 })
  const snapshot = Servers.panelSnapshot(listModel([proxy]))
  const result = Servers.filterPanel(snapshot, "api.localhost", "docker", true)
  assert.equal(snapshot.count, 3)
  assert.equal(result.groups["/work/shop"].stopCount, 2)
  assert.equal(result.firstMatch, 1)
  assert.equal(result.rows[0].serverId, "proxy")
  assert.equal(result.rows[1].localUrl, sites[1].url)
  assert.equal(result.rows[1].memoryOnly, true)
  assert.equal(Servers.filterPanel(snapshot, "caddy", "docker", true).rows.length, 3)
  assert.equal(Servers.filterPanel(snapshot, "", "lan", true).rows.length, 0)
})

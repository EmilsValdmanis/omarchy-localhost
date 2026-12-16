import assert from "node:assert/strict"
import test from "node:test"
import { loadQmlJs, plain } from "./support/qml_js.mjs"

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

test("applies discovery defaults without granting restart access", () => {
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
  assert.equal(fromDiscovery.serverId, "410:991:5173")
  assert.equal(fromDiscovery.projectRoot, "/work/app")
  assert.equal(fromDiscovery.probeTarget, "/health")
  assert.equal(fromDiscovery.lanAvailable, true)
  const missing = Servers.normalizeServer({})
  assert.equal(missing.restartAvailable, false)
  assert.equal(missing.cpuPercent, -1)
  assert.equal(missing.memoryBytes, -1)
})

function matches(server, query, filterId) {
  return Servers.filterPanel(Servers.panelSnapshot([server]), query, filterId, false).count === 1
}

test("search composes with port filters across names, paths, ports and containers", () => {
  const server = Servers.normalizeServer({ name: "Storefront", port: 5173, cwd: "/src/shop", source: "docker", containerId: "abc123" })
  for (const query of ["store", "5173", "/src", "abc123", "docker"])
    assert.equal(matches(server, query, "docker"), true)
  assert.equal(matches(server, "missing", "all"), false)
  assert.equal(matches(server, "store", "lan"), false)
})

test("search combines terms across fields in any order and respects the active filter", () => {
  const server = Servers.normalizeServer({ name: "web", framework: "Vite", port: 3002,
    projectRoot: "/work/atlas", gitBranch: "checkout-redesign", localUrl: "http://localhost:3002" })
  for (const query of ["atlas web", "  WEB   Checkout ", "3002 vite", "web :3002", "web atlas checkout 3002", "300", " "])
    assert.equal(matches(server, query, "all"), true, query)
  for (const query of ["api checkout", "web 3003", "atlas 3", "main web"])
    assert.equal(matches(server, query, "all"), false, query)
  assert.equal(matches(server, "web atlas", "docker"), false)
})

test("project grouping is stable, searchable and distinguishes repositories with the same name", () => {
  const rows = [
    { serverId: "web", name: "web", projectRoot: "/work/atlas", projectPath: "apps/web", port: 3000 },
    { serverId: "other", name: "web", projectRoot: "/other/atlas", port: 4000 },
    { serverId: "api", name: "api", projectRoot: "/work/atlas", projectPath: "apps/api", port: 8000 },
  ].map(row => plain(Servers.normalizeServer(row)))
  assert.deepEqual(rows.slice().sort((a, b) => Servers.compareServers(a, b, true)).map(row => row.serverId), ["other", "web", "api"])
  assert.deepEqual(rows.slice().sort((a, b) => Servers.compareServers(a, b, false)).map(row => row.serverId), ["web", "other", "api"])
  assert.deepEqual(plain(Servers.panelSnapshot(rows).groups), {
    "/work/atlas": { name: "atlas", branch: "", count: 2, stopCount: 2 },
    "/other/atlas": { name: "atlas", branch: "", count: 1, stopCount: 1 },
  })
  assert.equal(matches(rows[0], "atlas", "all"), true)
  assert.equal(matches(rows[2], "apps/api", "all"), true)
})

test("standalone Docker project uses its container name and stable ID", () => {
  const row = Servers.normalizeServer({ source: "docker", containerId: "123abc",
    projectRoot: "docker:123abc", name: "storybook" })
  assert.equal(Servers.panelSnapshot([row]).groups[row.projectRoot].name, "storybook")
})

test("branch labels use active worktrees of the same repository even while filtering", () => {
  const main = Servers.normalizeServer({ projectRoot: "/work/shop", gitCommonDir: "/work/shop/.git", gitBranch: "main" })
  const checkout = { ...main, projectRoot: "/trees/shop", gitBranch: "feature/Checkout" }
  const clone = { ...main, projectRoot: "/clone/shop", gitCommonDir: "/clone/shop/.git" }
  const detached = { ...checkout, gitBranch: "" }
  assert.equal(Servers.panelSnapshot([main, main, clone]).groups[main.projectRoot].branch, "")
  assert.equal(Servers.panelSnapshot([main, detached]).groups[detached.projectRoot].branch, "")
  assert.equal(Servers.filterPanel(Servers.panelSnapshot([main, checkout]), "feature", "all", true).groups[checkout.projectRoot].branch, "feature/Checkout")
  assert.equal(matches(checkout, "feature/check", "all"), true)
  assert.equal(matches(main, "feature/check", "all"), false)
})

test("panel filters keep resource samples and branch labels across sort changes", () => {
  const rows = [
    { serverId: "api", name: "API", projectRoot: "/work/shop", port: 4000, gitBranch: "main" },
    { serverId: "web", name: "Web", projectRoot: "/work/store", port: 3000, gitBranch: "feature" },
  ].map(row => plain(Servers.normalizeServer({ ...row, gitCommonDir: "/shared/.git", memoryHistory: [5, 6], cpuPercent: 1.5, cpuHistory: [0, 1.5] })))
  const snapshot = Servers.panelSnapshot(rows)
  const flat = Servers.filterPanel(snapshot, "", "all", false)
  const grouped = Servers.filterPanel(snapshot, "", "all", true)
  const match = Servers.filterPanel(snapshot, "feature web", "all", true)
  assert.equal(flat.rows[0].name, "Web")
  assert.equal(flat.rows[0], grouped.rows[1])
  assert.equal(flat.rows[0], match.rows[0])
  assert.deepEqual(plain(match.rows[0].memoryHistory), [5,6])
  assert.equal(match.rows[0].cpuPercent, 1.5)
  assert.deepEqual(plain(match.rows[0].cpuHistory), [0,1.5])
  assert.equal(match.groups["/work/store"].branch, "feature")
})

test("site filtering keeps parent context and distinguishes resource and stop targets", () => {
  const sites = [
    { host: "web.localhost", url: "http://web.localhost", backend: { containerId: "aaa", sameProject: true } },
    { host: "api.localhost", url: "http://api.localhost", cpuPercent: 22.5, cpuHistory: [22.5], backend: { containerId: "bbb", memoryOnly: true } },
  ]
  const proxy = Servers.normalizeServer({ serverId: "proxy", name: "Caddy", source: "docker",
    containerId: "ccc", projectRoot: "/work/shop", sites, port: 80 })
  const snapshot = Servers.panelSnapshot([proxy])
  const result = Servers.filterPanel(snapshot, "api.localhost", "docker", true)
  assert.equal(snapshot.count, 3)
  assert.equal(result.groups["/work/shop"].stopCount, 2)
  assert.equal(result.firstMatch, 1)
  assert.equal(result.rows[0].serverId, "proxy")
  assert.equal(result.rows[1].localUrl, sites[1].url)
  assert.equal(result.rows[1].memoryOnly, true)
  assert.equal(result.rows[1].cpuPercent, 22.5)
  assert.deepEqual(plain(result.rows[1].cpuHistory), [22.5])
  assert.equal(Servers.filterPanel(snapshot, "caddy", "docker", true).rows.length, 3)
  assert.equal(Servers.filterPanel(snapshot, "", "lan", true).rows.length, 0)
})

test("proxy search combines project metadata with one specific site", () => {
  const proxy = Servers.normalizeServer({ name: "Caddy", source: "docker", projectRoot: "/work/atlas",
    gitBranch: "checkout-redesign", cwd: "/work/atlas/infra", projectPath: "infra", port: 443,
    sites: ["shop", "docs"].map(name => ({ host: name + ".localhost", url: "https://" + name + ".localhost/" })) })
  const snapshot = Servers.panelSnapshot([proxy])
  for (const query of ["checkout-redesign shop.localhost", "shop.localhost infra", "ATLAS Shop.localhost checkout"]) {
    const result = Servers.filterPanel(snapshot, query, "docker", true)
    assert.equal(result.firstMatch, 1)
    assert.deepEqual(plain(result.rows.map(row => row.name)), ["Caddy", "shop.localhost"])
    assert.equal(result.rows[1].cwd, "")
  }
  assert.equal(Servers.filterPanel(snapshot, "shop.localhost docs.localhost", "all", true).rows.length, 0)
})

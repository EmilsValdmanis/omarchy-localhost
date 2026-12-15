import assert from "node:assert/strict"
import test from "node:test"

import { loadQmlJs, listModel } from "./support/qml_js.mjs"

const ListModelSync = loadQmlJs("ListModelSync.js")

function sync(model, rows) {
  return ListModelSync.sync(model, rows, "serverId", (a, b) => a.name === b.name && a.port === b.port)
}

test("stable scans use linear reads and never mutate the model", () => {
  const rows = Array.from({ length: 1000 }, (_, i) => ({ serverId: String(i), port: i + 3000 }))
  const model = listModel(rows)
  const first = model.rows[0]
  assert.equal(sync(model, rows), false)
  assert.equal(model.writes, 0)
  assert.ok(model.reads <= rows.length * 2)
  assert.equal(model.rows[0], first)
})

test("reordering searches local keys rather than repeatedly reading the model", () => {
  const rows = Array.from({ length: 300 }, (_, i) => ({ serverId: String(i) }))
  const model = listModel(rows)
  assert.equal(sync(model, rows.slice().reverse()), true)
  assert.ok(model.reads <= rows.length * 2)
  assert.deepEqual(model.rows.map(row => row.serverId), rows.map(row => row.serverId).reverse())
})

test("sync handles insertions, removals, reordering, edits and duplicate IDs", () => {
  const model = listModel([{ serverId: "a" }, { serverId: "b" }, { serverId: "c" }])
  const rows = [{ serverId: "c", name: "renamed" }, { serverId: "d" }, { serverId: "b" }]
  assert.equal(sync(model, [...rows, {}, { serverId: "d" }]), true)
  assert.deepEqual(model.rows, rows)
  assert.equal(sync(model, rows), false)
  assert.equal(sync(model, []), true)
  assert.equal(model.count, 0)
})

test("sync agrees with full replacement through repeated deterministic churn", () => {
  const model = listModel()
  for (let tick = 0; tick < 100; tick++) {
    const rows = Array.from({ length: 30 }, (_, i) => ({ serverId: String(i), name: `${tick}:${i}` }))
      .filter((_, i) => (i + tick) % 3 !== 0)
    if (tick % 2) rows.reverse()
    sync(model, rows)
    assert.deepEqual(model.rows, rows)
  }
})

test("prototype names are valid server IDs", () => {
  const model = listModel()
  sync(model, [{ serverId: "__proto__" }, { serverId: "constructor" }])
  assert.equal(model.count, 2)
})

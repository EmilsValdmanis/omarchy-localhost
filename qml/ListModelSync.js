function sync(model, entries, key, equal) {
  var incoming = Object.create(null)
  var rows = []
  for (var i = 0; i < entries.length; i++) {
    var row = entries[i]
    if (!row[key] || incoming[row[key]]) continue
    incoming[row[key]] = true
    rows.push(row)
  }
  var changed = false
  var currentKeys = []
  for (var old = model.count - 1; old >= 0; old--) {
    var oldKey = model.get(old)[key]
    if (incoming[oldKey]) currentKeys.push(oldKey)
    else {
      model.remove(old)
      changed = true
    }
  }
  currentKeys.reverse()
  for (var target = 0; target < rows.length; target++) {
    var next = rows[target]
    var nextKey = next[key]
    if (currentKeys[target] !== nextKey) {
      changed = true
      var current = currentKeys.indexOf(nextKey, target + 1)
      if (current === -1) {
        model.insert(target, next)
        currentKeys.splice(target, 0, nextKey)
        continue
      }
      model.move(current, target, 1)
      currentKeys.splice(current, 1)
      currentKeys.splice(target, 0, nextKey)
    }
    if (!equal(model.get(target), next)) {
      model.set(target, next)
      changed = true
    }
  }
  return changed
}

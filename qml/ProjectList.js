function entriesFor(servers, groups, grouped, collapsed) {
  var entries = []
  var previousRoot = ""
  for (var index = 0; index < servers.length; index++) {
    var server = servers[index]
    var projectRoot = server.projectRoot
    var folded = grouped && collapsed[projectRoot] === true
    if (grouped && projectRoot !== previousRoot) {
      var group = groups[projectRoot]
      entries.push({
        entryId: "project:" + projectRoot, projectRoot: projectRoot,
        projectHeader: true, siteLink: false, lastSite: false,
        name: group.name, branch: group.branch, count: group.count,
        collapsed: folded, serverIndex: -1, serverId: ""
      })
    }
    if (!folded) {
      var siteLink = server.siteLink === true
      var next = servers[index + 1]
      entries.push({
        entryId: "server:" + server.serverId, projectRoot: projectRoot,
        projectHeader: false, siteLink: siteLink,
        lastSite: siteLink && (!next || next.siteLink !== true || next.projectRoot !== projectRoot),
        name: "", branch: "", count: 0, collapsed: false,
        serverIndex: index, serverId: server.serverId
      })
    }
    previousRoot = projectRoot
  }
  return entries
}

function entriesEqual(left, right) {
  return left.entryId === right.entryId && left.projectRoot === right.projectRoot
    && left.projectHeader === right.projectHeader && left.siteLink === right.siteLink
    && left.lastSite === right.lastSite && left.name === right.name
    && left.branch === right.branch && left.count === right.count && left.collapsed === right.collapsed
    && left.serverIndex === right.serverIndex && left.serverId === right.serverId
}

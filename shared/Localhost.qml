pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import "../qml" as Internal
import "../qml/Preferences.js" as Preferences
import "../qml/Sources.js" as Sources

// One layout entry is instantiated once per screen. Keep the processes alive
// across screen changes, but release them when the last bar widget goes away.
QtObject {
  id: root
  property var widgets: []
  readonly property var primary: widgets[0] || null
  readonly property var preferences: primary?.preferences || Preferences.defaults
  readonly property var radar: loader.item

  function attach(widget) { widgets = widgets.concat([widget]) }
  function detach(widget) {
    widgets = widgets.filter(function(item) { return item && item !== widget })
  }
  function setting(key, fallback) {
    return primary ? primary.setting(key, fallback) : fallback
  }

  readonly property Loader loader: Loader {
    active: !!root.primary
    sourceComponent: Internal.RadarService {
      refreshIntervalSec: root.preferences.refreshIntervalSec
      includeDocker: root.preferences.includeDocker
      discoverProxySites: root.preferences.discoverProxySites
      enableLanSharing: root.preferences.enableLanSharing
      resourcesEnabled: Preferences.needsResources(root.preferences)
      ignoredPorts: String(root.setting("ignoredPorts", "") || "")
      skippedServices: Sources.savedServices(root.setting("skippedServices", {}))
      alwaysIncludePorts: String(root.setting("alwaysIncludePorts", "") || "")
      selectedLanInterface: String(root.setting("lanInterface", "") || "")
      panelActive: root.widgets.some(function(widget) { return widget && widget.opened })
    }
  }
}

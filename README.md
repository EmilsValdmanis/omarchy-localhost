# Localhost for Omarchy

[![Built for Omarchy](https://raw.githubusercontent.com/tcballard/omarchy-badges/75975e5b5bf75e7ede3764bcd2950046f7abfe2c/badges/v1/omarchy-plugin.svg)](https://github.com/tcballard/omarchy-badges)

Find your running dev servers in the Omarchy bar. Open the right worktree in
your browser, see what’s using CPU and RAM, or scan a QR code to try a change on your
phone. Localhost discovers native HTTP and HTTPS servers and published Docker
ports automatically.

![Localhost finds the checkout branch on port 3002 and shares the web app with a phone using a QR code](preview.gif)

Preview theme and wallpaper by Erik Johansson. [Motion Blur](https://github.com/erikrjohansson/omarchy-motion-blur-theme) · [Credits](THIRD_PARTY_NOTICES.md)

## Install

Localhost runs on Omarchy 4 / Quattro with the Quickshell bar.

```bash
omarchy plugin add https://github.com/EmilsValdmanis/omarchy-localhost.git --enable
```

This is the standard Marketplace install command. The optional `--enable` flag
turns on the widget during installation. To enable it later, run
`omarchy plugin enable emils.localhost`. No additional setup is required.

Start your dev server as usual, then click the Localhost icon on the right side
of the bar. The icon appears when a server is detected. To keep it visible
between projects, enable **Show when no servers are running** in the plugin settings.

## Customize Localhost

Click the gear beside Refresh or press `Ctrl+,` to open **Settings**.
Changes save immediately and apply across monitors. Press `Esc` to go back.

Under **Resources**, CPU and RAM each have three independent switches.
**Overview** controls the bar above the server list. **Per-server values**
and **Per-server charts** control the numbers and graphs in each row.
Turn off all six switches to stop resource sampling.

You can also change the bar icon and count, project grouping, refresh interval,
Docker and proxy discovery, LAN sharing and QR firewall prompts. Turning off
LAN sharing hides LAN links and disables QR sharing in Localhost. Your servers
keep their existing network bindings. You can still remove firewall rules
under **Access**.

**Reset to defaults** resets only the options on this page. Skipped services,
port rules and the LAN interface stay as configured. Edit port ranges and the
LAN interface in Omarchy's plugin settings.

## Find a server

Servers are grouped by project. When you run two worktrees of the same
repository, their headers show the branch names. Press `/` to search across
projects, branches, frameworks, hostnames and ports. Combine terms in any order,
like `atlas web`, `3002 checkout` or `checkout-redesign shop.localhost`. Proxy
sites also match the parent project's branch and path. Press `Enter` to open
the first match.

Click a port or double-click a row to open it. Select a row to use **Copy**
or **QR** in the bottom toolbar.

The CPU and RAM bars cover all detected servers, even when you filter the
list. Hover over a colored segment to see a project's share. The remaining
segments show other apps and the system, then idle CPU or available RAM.
Ports and aliases for the same process or container count once.

The **CPU overview** shows how much of the whole machine your servers use
and how much is busy overall. The **RAM overview** shows server usage and
total installed memory. Docker and native samples refresh at different times,
so their combined CPU reading can briefly exceed the system reading.

Each server row shows CPU and RAM trends for up to 30 samples. Points are
spaced by elapsed time. Hover over a graph to see how much time it covers.
Monitors share discovery and sampling. Opening the panel on any screen
switches to faster sampling until all panels are closed. In a row,
**100% CPU means one fully used core**. On an eight-core machine, that’s
12.5% in the overview. Native CPU readings appear after two samples.

Use `↑`/`↓` or `j`/`k` to select a row and `←`/`→` or `h`/`l` to choose a
toolbar action. `Enter` runs the selected action. Moving to a different server
resets it to Open. Hovering over the toolbar leaves your keyboard selection alone.

The footer shows what you can do with the current selection. Press `?` or
click **? Shortcuts** for the full keyboard reference. Scroll with the mouse
wheel, arrow keys or `j`/`k`. Press `Esc` or `?` to return. In the search
field, `?` is ordinary text.

| Key | Action |
| --- | --- |
| `y` or `Ctrl+C` | Copy the local URL |
| `Ctrl+Shift+C` | Copy the LAN URL when available |
| `q` | Show the QR code when LAN sharing is available |
| `t` / `e` | Open the project directory in a terminal / editor |
| `Alt+R` | Restart the server |
| `Delete` | Ask to stop the server |

Press `Esc` to leave the search field before using single-key shortcuts.

Discovery tries `HEAD /` first. If the server rejects that request, Localhost
tries `GET /health`, then `OPTIONS *`. It reuses the selected request for
periodic checks and native restarts. Rate limits and temporary server errors
also confirm HTTP without triggering more requests in the same scan. If all three
return errors, the server still appears. Automatic checks then use just the
first responding target. A manual refresh can try the alternatives again.
Probes use the `omarchy-localhost` user agent.

- **Docker Compose** — Hover over the Docker icon to see the service and its
  dependencies, including databases with private ports. A dot flags a problem.
  If the container listing exceeds 256 KiB, Localhost uses the complete rows
  within that limit and shows a warning that discovery is incomplete.
- **Proxy sites** — Localhost lists concrete local hostnames under each Docker proxy’s published port.
  For Caddy, it reads `*.localhost` routes from the last persisted configuration at
  `/config/caddy/autosave.json` in the container. Site discovery requires that file.
  Localhost skips site discovery for a Caddy container if its top-level routes and
  local hostnames, counted once per distinct listening port on each server, exceed
  4,096 entries in total.
  Localhost also reads Nginx server blocks from `nginx -T` (including virtual-host
  files) and Apache names and aliases from `httpd -S` or `apache2ctl -S`.
  Traefik discovery uses literal router `Host` rules from its local Docker provider.
  It reads provider settings and entry point addresses from command-line flags
  and supports the default Docker socket without label constraints.
  For the DDEV router, `ddev list -j` supplies URLs
  for running projects, including `*.ddev.site`. Site probes connect over loopback.
  Select a site to open or copy its URL. Caddy routes with a single identifiable
  Docker backend show the app's CPU and RAM history and let you restart or stop its
  container. The parent controls the proxy itself. Project-wide stops include
  backends from the same Compose project.
  Child rows also show CPU and RAM history for literal root Nginx proxy_pass and Apache
  ProxyPass routes, Traefik Host routers with one identifiable port-labeled Docker
  service, and DDEV projects with an identifiable web container on the router network.
  Aliases share the container sample. These child rows offer Open and Copy.
  Ctrl+R refreshes site discovery immediately.
- **Stop all** — Targets the whole project, including servers hidden by a
  search or fold. If multiple servers are affected, confirm the total once.
  If the targets change while you decide, Localhost cancels the stop.
- **Skipped** — Look here if a server is missing or you want to restore one
  you hid. Skipping an identified service follows it when its port changes.
- **Restart logs** — If a restarted native server fails to start serving requests,
  use **Open log** to read its output in your editor, even after its row disappears.

## Try it on your phone

Connect the phone to the same Wi-Fi as your computer. Start the server on a LAN
address and select **QR** in Localhost. For Vite, use the `--host` flag.

```bash
pnpm exec vite --host 0.0.0.0
```

If **QR** is disabled, check whether the server is listening only on
`127.0.0.1` or `::1`. If UFW blocks the connection, Localhost can authorize
the port for your subnet. Manage those rules under **Access**. If the panel
cannot read UFW rules, it shows a warning. Press `Ctrl+R` to retry.

## Terminal commands

The optional `omarchy-localhost` command uses the running widget's inventory.
It requires the widget to be enabled. After installing the plugin, link the
command into a directory on your `PATH` so it follows plugin updates.

```bash
mkdir -p "$HOME/.local/bin"
ln -s "${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/plugins/emils.localhost/omarchy-localhost" "$HOME/.local/bin/omarchy-localhost"
```

From a checkout, use `./omarchy-localhost` with the matching widget version.

```bash
omarchy-localhost list
omarchy-localhost list --json
omarchy-localhost open .
omarchy-localhost open web --cwd
omarchy-localhost copy shop.localhost
omarchy-localhost who 3000
omarchy-localhost qr 5173
omarchy-localhost wait api --timeout 60
omarchy-localhost watch
```

- **open**, **copy**, **qr** and **wait** accept a service name, project name,
  branch, port, proxy hostname or local URL. With no target or `.`, the closest
  matching working directory or project root wins. Use `open api --cwd` to
  find the current project's API even from a sibling package such as `web`.
  Interactive commands offer a numbered picker
  for ties. Scripts and **wait** report ambiguous matches and exit nonzero.
- **qr** starts the usual LAN sharing flow in the widget. Confirm any requested
  firewall change there. A successful action command means the widget accepted
  the request.
- **who** includes skipped listeners from the latest scan. It can only show
  listeners the widget detected. **list --json** returns the widget status
  object with `servers`, nested `sites`, `diagnostics` and scan warnings.
- **wait** prints the local URL when the server appears, with a default timeout
  of 30 seconds. An HTTP error can still count as discovery. **watch** checks
  the inventory every two seconds and prints changes until you press Ctrl+C.

## Optional keyboard shortcut

Add this binding to `~/.config/hypr/bindings.lua` to toggle the panel from
anywhere. Choose another key combination if this one is already in use.

```lua
o.bind("SUPER + SHIFT + L", "Localhost", "omarchy-shell emils.localhost toggle")
```

## Uninstall

Remove any firewall rules you added through **Access** before removing the plugin.
If you created the optional command link, remove it with
`unlink "$HOME/.local/bin/omarchy-localhost"`.

```bash
omarchy plugin remove emils.localhost
```

[Release notes](https://github.com/EmilsValdmanis/omarchy-localhost/releases) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)

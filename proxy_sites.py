"""Extract concrete hostname routes from local Docker proxies."""

from io import BytesIO
import json
from pathlib import Path
import re
import shlex
import subprocess
import tarfile
from urllib.parse import urlsplit

PROXY_HOST_RE = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:localhost|ddev\.site)")
TCP_LISTEN_PORT_RE = re.compile(r"(?:tcp[46]?/)?(?:\[[^\]]+\]|[^:/]*):([0-9]{1,5})(?:/tcp)?", re.IGNORECASE)
TRAEFIK_ENTRYPOINT_RE = re.compile(r"--entrypoints\.([^.]+)\.address")
TRAEFIK_ROUTER_RULE_RE = re.compile(r"traefik\.http\.routers\.[^.]+\.rule")
TRAEFIK_HOST_RE = re.compile(r"""Host\(\s*([`"])([\w.-]+)\1\s*\)""")
APACHE_SINGLE_VHOST_RE = re.compile(r"^\S+:([0-9]+)\s+(\S+)\s+\(", re.MULTILINE)
CADDY_AUTOSAVE_PATH = "/config/caddy/autosave.json"
MAX_ROUTE_ENTRIES = 4096


def read_caddy_config(container, run):
    # Read the persisted config as data. Docker exec cannot inherit a running
    # process's dropped privileges, so discovery must not launch Caddy again.
    data = run(["docker", "cp", f"{container}:{CADDY_AUTOSAVE_PATH}", "-"], binary=True)
    try:
        with tarfile.open(fileobj=BytesIO(data), mode="r:") as archive:
            member = archive.next()
            if (member is None or member.name != "autosave.json" or member.type != tarfile.REGTYPE
                    or member.sparse is not None or not 0 < member.size <= len(data)):
                raise ValueError("Invalid Caddy config archive")
            return archive.extractfile(member).read().decode("utf-8")
    except tarfile.TarError as error:
        raise ValueError("Invalid Caddy config archive") from error


def routes(pairs):
    grouped = {}
    for port, name in pairs:
        host = name.lower().removesuffix(".")
        if (0 < port <= 65535 and len(host) <= 253 and
                PROXY_HOST_RE.fullmatch(host)):
            grouped.setdefault(port, set()).add(host)
    return {port: sorted(hosts)[:16] for port, hosts in grouped.items()}


def nginx_config_args(command):
    """Keep the running nginx instance's configuration and prefix flags."""
    for index, binary in enumerate(command):
        if Path(binary).name == "nginx":
            break
    arguments = iter(command[index + 1:])
    config = []
    for arg in arguments:
        if arg[:2] in {"-c", "-p", "-g"}:
            config.extend((arg[:2], arg[2:] or next(arguments, "")))
    return config


def nginx_pairs(config, candidates=None):
    remaining = MAX_ROUTE_ENTRIES
    lexer = shlex.shlex(config, posix=True, punctuation_chars="{};")
    lexer.whitespace_split = True
    depth = 0
    server = None
    words = []
    for token in lexer:
        if not re.fullmatch(r"[{};]+", token):
            words.append(token)
            continue
        for char in token:
            if char == "{":
                depth += 1
                if words == ["server"]:
                    server = depth
                    hosts, ports = [], []
                    targets, locations, safe = [], [], True
                elif server is not None:
                    locations.append(words)
                    safe &= depth == server + 1 and words == ["location", "/"]
            elif char == "}":
                if server == depth:
                    remaining -= len(hosts) * max(1, len(ports))
                    if remaining < 0:
                        raise ValueError("Too many nginx routes")
                    for port in ports or [80]:
                        for host in hosts:
                            if candidates is not None:
                                target = targets[0] if safe and len(locations) == len(targets) == 1 else None
                                candidates.setdefault((port, host.lower().rstrip(".")), []).append(target)
                            yield port, host
                    server = None
                depth -= 1
            elif server is not None and words:
                if words[0] == "proxy_pass" and depth == server + 1 and len(words) == 2:
                    targets.append(literal_host(words[1]))
                elif words[0] not in {"listen", "server_name", "ssl_certificate", "ssl_certificate_key", "proxy_set_header"}:
                    safe = False
                if words[0] == "server_name":
                    hosts.extend(words[1:])
                elif words[0] == "listen" and len(words) > 1:
                    port = words[1].split(":")[-1]
                    ports.append(int(port) if re.fullmatch(r"[0-9]{1,5}", port) else 0)
            words = []


def apache_pairs(config):
    port = 0
    for line in config.splitlines():
        direct = APACHE_SINGLE_VHOST_RE.match(line)
        named = re.match(r"\s*port (\d+) namevhost (\S+)", line)
        alias = re.match(r"\s+alias (\S+)", line)
        if match := direct or named:
            port = int(match[1])
            yield port, match[2]
        elif alias:
            yield port, alias[1]
        else:
            port = 0


def apache_config_aliases(config, single_hosts, candidates=None):
    """Read aliases omitted from -S for addresses with only one virtual host."""
    remaining = MAX_ROUTE_ENTRIES
    ports = []
    primary = ""
    aliases = []
    inherited_routing = False
    for line in config.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not ports and re.match(r"(?:ProxyPass(?:Match)?|RewriteRule)\s", line, re.I):
            inherited_routing = True
        if match := re.fullmatch(r"<VirtualHost\s+(.+)>", line, re.IGNORECASE):
            ports = [
                int(endpoint[1]) for address in shlex.split(match[1])
                if (endpoint := TCP_LISTEN_PORT_RE.fullmatch(address))
            ]
            primary, aliases, targets, safe = "", [], [], True
        elif line.lower() == "</virtualhost>":
            remaining -= len(ports) * (1 + len(aliases))
            if remaining < 0:
                raise ValueError("Too many Apache routes")
            for port in ports:
                if candidates is not None:
                    for host in [primary, *aliases]:
                        candidates.setdefault((port, host.lower().rstrip(".")), []).append(
                            targets[0] if safe and len(targets) == 1 else None)
                if (port, primary) in single_hosts:
                    yield from ((port, alias) for alias in aliases)
            ports = []
        elif ports:
            parts = line.split(maxsplit=1)
            if len(parts) != 2:
                safe = False
                continue
            directive, value = parts
            if directive.lower() == "servername":
                name = shlex.split(value)
                primary = name[0].lower().removesuffix(".") if name else ""
            elif directive.lower() == "serveralias":
                aliases.extend(shlex.split(value))
            elif directive.lower() == "proxypass":
                args = shlex.split(value)
                targets.append(literal_host(args[1]) if len(args) == 2 and args[0] == "/" else None)
            elif directive.lower() != "proxypassreverse":
                safe = False
    if candidates is not None and inherited_routing:
        candidates.clear()


def apache_sites(execute, binary, run):
    command = [*execute, "sh", "-c", 'exec "$@" 2>&1', "sh", binary]
    vhosts = run([*command, "-S"])
    pairs = list(apache_pairs(vhosts))
    single_hosts = {(int(port), host.lower().removesuffix(".")) for port, host in APACHE_SINGLE_VHOST_RE.findall(vhosts)}
    candidates = {}
    if pairs:
        module = "modules/mod_info.so" if binary == "httpd" else "/usr/lib/apache2/modules/mod_info.so"
        try:
            config = run([*command, "-t", "-D", "DUMP_CONFIG", "-C", f"LoadModule info_module {module}"])
            aliases = list(apache_config_aliases(config, single_hosts, candidates))
            pairs.extend(aliases)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return routes(pairs)
    return attributed(routes(pairs), candidates, execute[-1], run)


def traefik_options(command):
    options = {}
    for arg in command:
        if arg.startswith("--"):
            flag, equals, value = arg.partition("=")
            options[flag.lower()] = value if equals else "true"
    return options


def uses_local_docker_provider(options):
    return (
        options.get("--providers.docker", "true").lower() != "false"
        and any(option == "--providers.docker" or option.startswith("--providers.docker.") for option in options)
        and not options.get("--providers.docker.constraints")
        and options.get("--providers.docker.endpoint", "unix:///var/run/docker.sock") == "unix:///var/run/docker.sock"
    )


def traefik_entrypoints(options):
    entries = {}
    for flag, value in options.items():
        name = TRAEFIK_ENTRYPOINT_RE.fullmatch(flag)
        address = TCP_LISTEN_PORT_RE.fullmatch(value)
        if name and address:
            entries[name[1]] = int(address[1])
    defaults = [name for name in entries if name != "traefik"
                and options.get(f"--entrypoints.{name}.asdefault", "").lower() == "true"]
    if not defaults:
        defaults = [name for name in entries if name != "traefik"]
    return entries, [entries[name] for name in defaults]


def traefik_sites(options, ids, rows, container, run):
    entries, defaults = traefik_entrypoints(options)
    exposed = options.get("--providers.docker.exposedbydefault", "true")
    owners = {}
    router_counts = {}
    routers = []
    can_attribute = len(rows) == len(ids)
    remaining = MAX_ROUTE_ENTRIES

    for index, labels in enumerate(rows):
        row = {k.lower(): v for k, v in (labels or {}).items()}
        if row.get("traefik.enable", exposed).lower() != "true":
            continue
        owner = ids[index] if index < len(ids) else None
        services = {}
        for key, value in row.items():
            parts = key.split(".")
            if parts[:3] == ["traefik", "http", "services"] and len(parts) > 4:
                owners.setdefault(parts[3], set()).add(owner)
                services.setdefault(parts[3], {})[".".join(parts[4:])] = value
        for key, rule in row.items():
            if not TRAEFIK_ROUTER_RULE_RE.fullmatch(key):
                continue
            router_counts[key] = router_counts.get(key, 0) + 1
            prefix = key[:-4]
            hosts = []
            for clause in rule.split("||"):
                match = TRAEFIK_HOST_RE.fullmatch(clause.strip())
                if match and not match[2].endswith(".."):
                    hosts.append(match[2].lower().removesuffix("."))
                else:
                    can_attribute = False
            if not hosts:
                continue
            names = row.get(prefix + "entrypoints", "").lower()
            ports = [entries.get(name.strip(), 0) for name in names.split(",")] if names else defaults
            remaining -= len(ports) * len(hosts)
            if remaining < 0:
                return {}
            service = row.get(prefix + "service", next(iter(services)) if len(services) == 1 else "")
            config = services.get(service, {})
            valid = (len(config) == 1 and config.get("loadbalancer.server.port", "").isdigit()
                     and not row.get(prefix + "middlewares") and not row.get("traefik.docker.network"))
            routers.append((key, ports, hosts, owner, service if valid else None))

    candidates = {}
    for key, ports, hosts, owner, service in routers:
        valid = can_attribute and router_counts[key] == 1 and service and owners[service] == {owner}
        for port in ports:
            for host in hosts:
                candidates.setdefault((port, host), []).append(owner if valid else None)
    return attributed(routes(candidates), candidates, container, run, network=options.get("--providers.docker.network"))


def ddev_sites(projects, ports, container, run):
    published_to_internal = {}
    for internal, bindings in ports.items():
        if internal.endswith("/tcp"):
            for binding in bindings or []:
                published_to_internal.setdefault(binding["HostPort"], set()).add(int(internal.split("/")[0]))
    candidates = {}
    remaining = MAX_ROUTE_ENTRIES
    for project in projects:
        if project.get("status") != "running":
            continue
        pairs = set()
        for key in ("primary_url", "httpurl", "httpsurl"):
            url = urlsplit(project.get(key) or "")
            if url.scheme in ("http", "https") and url.hostname:
                published = str(url.port or (443 if url.scheme == "https" else 80))
                internal_ports = published_to_internal.get(published, ())
                remaining -= len(internal_ports)
                if remaining < 0:
                    return {}
                pairs.update((port, url.hostname) for port in internal_ports)
        for pair in pairs:
            candidates.setdefault(pair, []).append(project.get("name"))
    return attributed(routes(candidates), candidates, container, run, ddev=True)


def docker_endpoints(run, ddev=False):
    ids = run(["docker", "ps", "-q", "--no-trunc"]).split()
    if not ids or len(ids) > 512 or any(not re.fullmatch("[0-9a-f]{64}", i) for i in ids):
        return {}
    fmt = (
        '[{{json .Id}},{{json .Name}},{{json .State.Running}},{{json .NetworkSettings.Networks}},'
        '{{json (index .Config.Labels "com.docker.compose.project")}},'
        '{{json (index .Config.Labels "com.docker.compose.project.working_dir")}}]'
    )
    if ddev:
        fmt = fmt[:-1] + (',{{json (index .Config.Labels "com.ddev.site-name")}},'
                          '{{json (index .Config.Labels "com.docker.compose.service")}}]')
    lines = run(["docker", "inspect", "--format", fmt, *ids]).splitlines()
    if ddev:
        return {i: (name.lstrip("/"), networks or {}, (site, service))
                for i, name, running, networks, _, _, site, service in map(json.loads, lines) if running}
    return {
        container_id: (name.lstrip("/"), networks or {}, (project, directory))
        for container_id, name, running, networks, project, directory in map(json.loads, lines) if running
    }


def endpoint_aliases(networks, endpoints):
    owners = {}
    for i, (name, attached, _) in endpoints.items():
        for network in networks.keys() & attached.keys():
            endpoint = attached[network]
            aliases = [name, i, i[:12], endpoint.get("IPAddress"),
                       *(endpoint.get("Aliases") or []), *(endpoint.get("DNSNames") or [])]
            for alias in aliases:
                if alias:
                    owners.setdefault(alias, set()).add(i)
    return owners


def attributed(sites, candidates, container, run, *, ddev=False, network=None):
    if not any(any(targets) for targets in candidates.values()):
        return sites
    try:
        endpoints = docker_endpoints(run, ddev)
    except (OSError, ValueError, TypeError, KeyError, TimeoutError, subprocess.TimeoutExpired):
        return sites
    networks = endpoints.get(container, ("", {}, ()))[1]
    if network:
        networks = {network: networks[network]} if network in networks else {}
    if ddev:
        owners = {}
        for owner, (_, attached, (site, service)) in endpoints.items():
            if site and service == "web" and networks.keys() & attached.keys():
                owners.setdefault(site, set()).add(owner)
    else:
        owners = endpoint_aliases(networks, endpoints)
    for port, hosts in sites.items():
        for index, host in enumerate(hosts):
            targets = candidates.get((port, host), [])
            if len(targets) != 1 or not targets[0]:
                continue
            matches = owners.get(targets[0], ())
            if len(matches) == 1 and container not in matches:
                owner = next(iter(matches))
                hosts[index] = {"host": host, "backend": {"containerId": owner[:12],
                                "name": endpoints[owner][0], "memoryOnly": True}}
    return sites


def literal_host(url):
    match = re.fullmatch(r"https?://([\w.-]+)(?::([0-9]{1,5}))?/?", url)
    if match and 0 < int(match[2] or 80) <= 65535:
        return match[1]


def backend_for(routes, container, endpoints, aliases):
    _, _, project = endpoints.get(container, ("", {}, ()))
    owners = set()

    def collect(route):
        for handler in route.get("handle", []):
            if handler.get("handler") == "reverse_proxy":
                if handler.get("dynamic_upstreams") or not handler.get("upstreams"):
                    owners.add(None)
                for upstream in handler.get("upstreams", []):
                    dial = re.fullmatch(r"([a-zA-Z0-9_.-]+):([0-9]+)", upstream.get("dial", ""))
                    matches = aliases.get(dial[1]) if dial and 0 < int(dial[2]) <= 65535 else None
                    owners.update(matches or {None})
            for nested in handler.get("routes", []):
                collect(nested)

    for route in routes:
        collect(route)
    if len(owners) == 1:
        owner = owners.pop()
        if owner and owner != container:
            name, _, owner_project = endpoints[owner]
            return {"containerId": owner[:12], "name": name, "sameProject": all(project) and project == owner_project}


def caddy_sites(config, container, run):
    servers = ((json.loads(config).get("apps") or {}).get("http") or {}).get("servers") or {}
    remaining = MAX_ROUTE_ENTRIES
    groups = []
    for server in servers.values():
        server_routes = server.get("routes", [])
        if not server_routes:
            continue
        hosts = [
            name for route in server_routes for matcher in route.get("match", [])
            for name in matcher.get("host", [])
            if isinstance(name, str) and name.lower().removesuffix(".").endswith(".localhost")
        ]
        ports = dict.fromkeys(int(match[1]) for address in server.get("listen", [])
                              if (match := TCP_LISTEN_PORT_RE.fullmatch(address)))
        # Budget both hostname pairs and route references across the whole config
        # before expanding either. Repeated hostnames still cost work to process.
        remaining -= len(ports) * (len(hosts) + len(server_routes))
        if remaining < 0:
            return {}
        groups.append((ports, hosts, server_routes))
    sites = routes((port, host) for ports, hosts, _ in groups for port in ports for host in hosts)
    if not sites or '"reverse_proxy"' not in config:
        return sites
    try:
        endpoints = docker_endpoints(run)
    except (OSError, ValueError, TypeError, KeyError, TimeoutError, subprocess.TimeoutExpired):
        return sites
    aliases = endpoint_aliases(endpoints.get(container, ("", {}, ()))[1], endpoints)
    routes_by_port = {}
    for ports, _, server_routes in groups:
        for port in ports:
            if port in sites:
                routes_by_port.setdefault(port, []).extend(server_routes)
    for port, hosts in sites.items():
        for index, host in enumerate(hosts):
            applicable = []
            for route in routes_by_port[port]:
                matchers = route.get("match") or [{}]
                if any(not m.get("host") or any(h.lower().rstrip(".") == host or "*" in h
                                                for h in m["host"]) for m in matchers):
                    applicable.append(route)
            backend = backend_for(applicable, container, endpoints, aliases)
            if backend:
                hosts[index] = {"host": host, "backend": backend}
    return sites


def extract(container, command, name, ports, run):
    # Docker records both direct commands and entrypoints that exec caddy run.
    if any(Path(binary).name == "caddy" and verb == "run" for binary, verb in zip(command, command[1:])):
        return caddy_sites(read_caddy_config(container, run), container, run)
    binaries = {Path(arg).name for arg in command if not arg.startswith("-")}
    execute = ["docker", "exec", container]
    if name == "/ddev-router":
        projects = json.loads(run(["ddev", "list", "-j"]))["raw"] or []
        return ddev_sites(projects, ports, container, run)
    if "nginx" in binaries:
        config = run([*execute, "nginx", "-T", *nginx_config_args(command)])
        candidates = {}
        sites = routes(nginx_pairs(config, candidates))
        if re.search(r"\bupstream\s+|\brewrite\s+", config):
            return sites
        return attributed(sites, candidates, container, run)
    if binaries & {"apache2", "apache2-foreground", "httpd", "httpd-foreground", "apache2ctl"}:
        binary = "httpd" if binaries & {"httpd", "httpd-foreground"} else "apache2ctl"
        return apache_sites(execute, binary, run)
    options = traefik_options(command)
    if uses_local_docker_provider(options):
        ids = run(["docker", "ps", "-q"]).split()
        if len(ids) > 512 or any(not re.fullmatch("[0-9a-f]{12,64}", i) for i in ids):
            raise ValueError("Invalid container inventory")
        if ids:
            labels = run(["docker", "inspect", "--format", "{{json .Config.Labels}}", *ids])
            return traefik_sites(options, ids, list(map(json.loads, labels.splitlines())), container, run)
    return {}

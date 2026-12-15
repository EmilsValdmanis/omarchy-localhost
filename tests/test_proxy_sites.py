import json
import unittest
from unittest import mock

import proxy_sites
from proxy_sites import backend_for, apache_pairs, endpoint_aliases, extract, nginx_pairs, routes, traefik_options, traefik_sites


class ProxySitesTests(unittest.TestCase):
    def test_caddy_checks_total_expansion_before_building_sites(self):
        config = json.dumps({"apps": {"http": {"servers": {
            "app": {"listen": [":80", "[::]:80", ":443"], "routes": [
                {"match": [{"host": ["app.localhost", "app.localhost"]}]},
            ]},
            "fallback": {"listen": [":80"], "routes": [{}]},
        }}}})
        # Two distinct ports each get two host entries and one route.
        # The second server contributes one more route on port 80.
        with mock.patch.object(proxy_sites, "MAX_ROUTE_ENTRIES", 7):
            self.assertEqual(proxy_sites.caddy_sites(config, "proxy", self.fail),
                             {80: ["app.localhost"], 443: ["app.localhost"]})
        with mock.patch.object(proxy_sites, "MAX_ROUTE_ENTRIES", 6), \
                mock.patch.object(proxy_sites, "routes") as build_sites:
            self.assertEqual(proxy_sites.caddy_sites(config, "proxy", self.fail), {})
            build_sites.assert_not_called()

    def test_nested_caddy_upstream_requires_unique_shared_network_identity(self):
        proxy, app, other = ("a" * 64, "b" * 64, "c" * 64)
        project = ("stack", "/work/stack")
        endpoints = {
            proxy: ("proxy", {"stack": {}}, project),
            app: ("cms-1", {"stack": {"Aliases": ["cms"]}}, project),
            other: ("unrelated", {"elsewhere": {"Aliases": ["cms"]}}, ("other", "/work/other")),
        }
        upstreams = [{"dial": "cms:3000"}]
        nested = [{"handle": [{"handler": "subroute", "routes": [{"match": [{"path": ["/admin"]}],
                   "handle": [{"handler": "reverse_proxy", "upstreams": upstreams}]}]}]}]
        def backend():
            return backend_for(nested, proxy, endpoints, endpoint_aliases(endpoints[proxy][1], endpoints))

        self.assertEqual(backend(),
                         {"name": "cms-1", "containerId": app[:12], "sameProject": True})
        upstreams.append({"dial": "missing:3000"})
        self.assertIsNone(backend())
        upstreams.pop()
        endpoints[other][1]["stack"] = {"Aliases": ["cms"]}
        self.assertIsNone(backend())

    def test_nginx_dump_with_included_virtual_hosts(self):
        dump = """events {} http { include conf.d/*.conf; }
# configuration file /etc/nginx/conf.d/apps.conf:
server { listen [::]:8443 ssl; server_name "a.localhost" *.localhost;
location / { return 200; } }
server { server_name b.localhost; }
"""
        self.assertEqual(routes(nginx_pairs(dump)), {8443: ["a.localhost"], 80: ["b.localhost"]})

    def test_apache_named_and_single_hosts(self):
        dump = """*:80 is a NameVirtualHost
         port 80 namevhost first.localhost (/conf:1)
                 alias alias.localhost
*:443 secure.localhost (/conf:2)"""
        self.assertEqual(routes(apache_pairs(dump)),
                         {80: ["alias.localhost", "first.localhost"], 443: ["secure.localhost"]})

    def test_apache_recovers_single_virtual_host_aliases_omitted_from_dash_s(self):
        def run(command):
            if command[-1] == "-S":
                return "*:8080 apache.localhost (/conf:1)"
            self.assertIn("DUMP_CONFIG", command)
            return """<VirtualHost *:8080>
  ServerName apache.localhost
  ServerAlias alias.localhost *.localhost
</VirtualHost>
<VirtualHost *:8080>
  ServerName inactive.localhost
  ServerAlias inactive-alias.localhost
</VirtualHost>"""

        self.assertEqual(extract("id", ["httpd-foreground"], "proxy", {}, run),
                         {8080: ["alias.localhost", "apache.localhost"]})

    def test_traefik_entrypoint_and_literal_host(self):
        options = traefik_options(["--entrypoints.http.address=:8081", "--entryPoints.secure.address=:444"])
        labels = {"traefik.http.routers.app.rule": "Host(`app.localhost`) || HostRegexp(`.*`)",
                  "traefik.http.routers.app.entrypoints": "secure"}
        self.assertEqual(traefik_sites(options, ["app"], [labels], "proxy", self.fail), {444: ["app.localhost"]})
        labels["traefik.http.routers.app.rule"] = 'Host("app.localhost..")'
        self.assertEqual(traefik_sites(options, ["app"], [labels], "proxy", self.fail), {})

    def test_traefik_uses_default_tcp_entrypoint_for_unassigned_routers(self):
        options = traefik_options([
            "--entrypoints.web.address=:80",
            "--entrypoints.secure.address=:443/tcp",
            "--entrypoints.secure.asDefault",
            "--entrypoints.quic.address=:443/udp",
            "--providers.docker.exposedByDefault=false",
        ])
        labels = [
            {"traefik.enable": "true", "traefik.http.routers.app.rule": "Host(`app.localhost`)"},
            {"traefik.enable": "true", "traefik.http.routers.api.rule": "Host(`api.localhost`) && PathPrefix(`/api`)"},
            {"traefik.http.routers.disabled.rule": "Host(`disabled.localhost`)"},
        ]
        self.assertEqual(traefik_sites(options, ["app", "api", "disabled"], labels, "proxy", self.fail), {443: ["app.localhost"]})

    def test_traefik_backend_requires_unambiguous_router_and_service(self):
        proxy, app = "a" * 64, "b" * 64
        options = traefik_options(["--entrypoints.http.address=:80"])
        labels = {"traefik.http.routers.web.rule": "Host(`app.localhost`)",
                  "traefik.http.services.web.loadbalancer.server.port": "3000"}

        def run(command):
            if "ps" in command:
                return f"{proxy} {app}"
            return "\n".join(json.dumps([i, i[:12], True, {"net": {}}, "", ""]) for i in [proxy, app])

        def site(other):
            return traefik_sites(options, [proxy[:12], app[:12]], [other, labels], proxy, run)[80][0]

        self.assertEqual(site({})["backend"]["containerId"], app[:12])
        labels["traefik.http.routers.web.rule"] = 'Host("APP.localhost.")'
        self.assertEqual(site({})["backend"]["containerId"], app[:12])
        self.assertEqual(site(labels), "app.localhost")
        self.assertEqual(site({"traefik.http.services.web.loadbalancer.server.port": "5000"}), "app.localhost")
        labels["traefik.http.routers.web.middlewares"] = "rewrite"
        self.assertEqual(site({}), "app.localhost")

    def test_traefik_does_not_read_labels_for_a_different_docker_provider(self):
        for flag in ("--providers.docker=false", "--providers.docker.endpoint=tcp://docker:2375",
                     "--providers.docker.constraints=Label(`proxy`,`custom`)"):
            with self.subTest(flag=flag):
                def run(_):
                    self.fail("unsupported providers must not read local container labels")
                self.assertEqual(extract("id", ["traefik", flag], "proxy", {}, run), {})

    def test_nginx_uses_running_instances_config_path_and_prefix(self):
        def run(command):
            self.assertEqual(command, ["docker", "exec", "id", "nginx", "-T",
                                       "-c", "/custom/nginx.conf", "-p", "/custom", "-g", "daemon off;"])
            return "http { server { listen 8080; server_name app.localhost; } }"

        sites = extract("id", ["/entrypoint", "nginx", "-c", "/custom/nginx.conf", "-p/custom",
                               "-g", "daemon off;"], "proxy", {}, run)
        self.assertEqual(sites, {8080: ["app.localhost"]})

    def test_ddev_matches_router_binding(self):
        projects = [{"status": "running", "primary_url": "https://app.ddev.site:8443"},
                    {"status": "stopped", "primary_url": "https://old.ddev.site:8443"}]
        sites = extract("id", [], "/ddev-router", {"443/tcp": [{"HostPort": "8443"}]},
                        lambda _: json.dumps({"raw": projects}))
        self.assertEqual(sites, {443: ["app.ddev.site"]})

    def test_literal_root_proxy_memory_requires_a_unique_network_owner(self):
        proxy, app, replica = ("a" * 64, "b" * 64, "c" * 64)
        config = "server { server_name app.localhost; location / { proxy_pass http://app:8080; } }"
        owners = [proxy, app]

        def run(command):
            if "-T" in command:
                return config
            if "ps" in command:
                return " ".join(owners)
            return "\n".join(json.dumps([i, i[:12], True, {"net": {"Aliases": ["app"] if i != proxy else []}},
                                         "", ""]) for i in owners)

        def site():
            return extract(proxy, ["nginx"], "proxy", {}, run)[80][0]

        self.assertEqual(site()["backend"]["containerId"], app[:12])
        self.assertTrue(site()["backend"]["memoryOnly"])
        owners.append(replica)
        self.assertEqual(site(), "app.localhost")
        owners.pop()
        config = config.replace("location / ", "location /api ")
        self.assertEqual(site(), "app.localhost")

    def test_ddev_requires_one_running_project_web_container_on_router_network(self):
        proxy, app, replica = ("a" * 64, "b" * 64, "c" * 64)
        ids = [proxy, app]
        project = {"status": "running", "name": "blog", "httpsurl": "https://blog.ddev.site"}

        def run(command):
            if command[0] == "ddev":
                return json.dumps({"raw": [project]})
            if "ps" in command:
                return " ".join(ids)
            self.assertIn("com.ddev.site-name", command[3])
            return "\n".join(json.dumps([i, i[:12], True, {"net": {}}, "", "", "blog",
                                         "router" if i == proxy else "web"]) for i in ids)

        def site():
            return extract(proxy, [], "/ddev-router", {"443/tcp": [{"HostPort": "443"}]}, run)[443][0]

        self.assertEqual(site()["backend"]["containerId"], app[:12])
        ids.append(replica)
        self.assertEqual(site(), "blog.ddev.site")

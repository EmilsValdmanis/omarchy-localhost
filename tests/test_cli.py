"""Portable CLI tests using a fake omarchy-shell with an argument log."""

import io
import json
import os
import runpy
from unittest import mock
from pathlib import Path
import subprocess
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "omarchy-localhost"


class CliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.cwd = self.root / "atlas/apps/web/src"
        self.cwd.mkdir(parents=True)
        self.log = self.root / "calls"
        shell = self.root / "omarchy-shell"
        shell.write_text('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["CALLS"], "a") as log:
    print(json.dumps(sys.argv[1:]), file=log)
if sys.argv[1] != "emils.localhost":
    sys.exit(1)
print(os.environ["STATUS"] if sys.argv[2] == "status" else os.environ.get("REPLY", "ok"))
''')
        shell.chmod(0o755)
        self.web = {"id": "42:99:3000", "name": "@atlas/web", "pid": 42, "port": 3000,
                    "localUrl": "http://localhost:3000", "lanUrl": "http://192.168.1.2:3000",
                    "gitBranch": "main", "projectRoot": str(self.root / "atlas"), "cwd": str(self.cwd.parent)}
        self.api = {**self.web, "name": "atlas / api", "id": "docker:abc:8000", "pid": 0, "port": 8000,
                    "containerId": "abc", "localUrl": "http://localhost:8000", "lanUrl": "",
                    "cwd": str(self.root / "atlas/apps/api")}
        self.data = {"servers": [self.web, self.api]}

    def cli(self, *args, success=True, **extra):
        env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"],
                   CALLS=str(self.log), STATUS=json.dumps(self.data))
        env.update(extra)
        result = subprocess.run([CLI, *args], env=env, text=True, capture_output=True,
                                stdin=subprocess.DEVNULL, cwd=self.cwd, timeout=6)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout if success else result.stderr

    def calls(self):
        return [json.loads(line)[1:] for line in self.log.read_text().splitlines()]

    def test_list_and_who_include_pid_branch_diagnostics_and_site(self):
        self.api["sites"] = [{"host": "shop.localhost", "url": "http://shop.localhost:8000/"}]
        self.data["diagnostics"] = [{"port": 6379, "pid": 50, "process": "redis", "reason": "non-http"},
                                    {"port": 0, "ports": [4000], "process": "hidden", "reason": "skipped-service"}]
        self.assertEqual(json.loads(self.cli("list", "--json")), self.data)
        self.assertIn("shop.localhost", self.cli("list"))
        who = self.cli("who", "3000")
        for field in ("main", "PID 42", str(self.cwd.parent)):
            self.assertIn(field, who)
        self.assertNotIn("api", who)
        self.assertIn("PID 50", self.cli("who", "6379"))
        self.assertIn("hidden", self.cli("who", "4000"))
        self.assertIn("No detected", self.cli("who", "9000", success=False))
        self.assertIn("65535", self.cli("who", "65536", success=False))

    def test_current_directory_prefers_closest_package_and_respects_worktree_boundary(self):
        other = {**self.web, "id": "other", "cwd": str(self.root / "atlas-other/apps/web"),
                 "projectRoot": str(self.root / "atlas-other"), "gitBranch": "checkout"}
        self.data["servers"].insert(0, other)
        self.cli("open", ".")
        self.cli("open", "api", "--cwd")
        self.cli("copy", "web", "--cwd")
        self.cli("open", "checkout")
        self.assertEqual([call[2] for call in self.calls() if call[0] == "request"],
                         [self.web["id"], self.api["id"], self.web["id"], "other"])
        self.cwd = self.root / "atlas-other2"
        self.cwd.mkdir()
        self.assertIn("No matching", self.cli("open", ".", success=False))

    def test_ambiguous_and_deleted_directories_never_choose_the_first_row(self):
        self.cwd = self.root / "atlas"
        self.assertIn("Multiple matches", self.cli("open", success=False))
        self.assertIn("Multiple matches", self.cli("wait", "main", success=False))
        self.web["cwdDeleted"] = True
        self.api["cwdDeleted"] = True
        self.assertIn("No matching", self.cli("open", ".", success=False))
        self.assertEqual(self.calls(), [["status"]] * 3)

    def test_proxy_site_and_qr_use_current_ids_and_urls(self):
        self.api["sites"] = [{"host": "shop.localhost", "url": "https://shop.localhost:8000/"}]
        self.cli("copy", "shop.localhost")
        self.cli("qr", ":3000")
        self.assertIn("LAN sharing", self.cli("qr", "api", success=False))
        self.assertIn("Multiple", self.cli("open", "8000", success=False))
        self.assertEqual([call for call in self.calls() if call[0] == "request"], [
            ["request", "copy", self.api["id"], "https://shop.localhost:8000/"],
            ["request", "qr", self.web["id"], self.web["lanUrl"]]])

    def test_wait_prints_url_and_times_out_without_acting(self):
        self.assertEqual(self.cli("wait", "api").strip(), self.api["localUrl"])
        self.assertIn("Timed out", self.cli("wait", "missing", "--timeout", "1", success=False))
        self.assertTrue(all(call == ["status"] for call in self.calls()))

    def test_watch_only_prints_changes(self):
        main = runpy.run_path(str(CLI))["main"]
        with mock.patch.dict(main.__globals__, inventory=mock.Mock(side_effect=[self.data, self.data, {"servers": []}])), \
                mock.patch("time.sleep", side_effect=[None, None, KeyboardInterrupt]), \
                mock.patch("sys.argv", [str(CLI), "watch"]), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            with self.assertRaises(KeyboardInterrupt):
                main()
            self.assertEqual(out.getvalue().count("PID 42"), 1)
            self.assertTrue(out.getvalue().endswith("No servers detected.\n"))

    def test_missing_or_stale_widget_and_terminal_control_characters(self):
        self.assertIn("Invalid Localhost", self.cli("list", success=False, STATUS="unknown method"))
        self.assertIn("changed", self.cli("copy", "3000", success=False, REPLY="Server changed"))
        self.web["name"] = "web\x1b[2J\n"
        self.assertNotIn("\x1b", self.cli("list"))
        self.assertEqual(json.loads(self.cli("list", "--json")), self.data)

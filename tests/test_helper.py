import os
import io
import http.client
import json
from contextlib import redirect_stdout
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import venv
from pathlib import Path
from unittest import mock

import localhost_helper as helper
import resource_sampling as sampling


class ProcessInspectionTests(unittest.TestCase):
    def test_native_service_follows_storybook_across_ports_but_keeps_distinct_launches(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "node_modules/.pnpm/storybook@9/node_modules/storybook/bin/index.cjs"
            entry.parent.mkdir(parents=True)
            entry.touch()
            process = {"cwd": directory, "project": {"root": directory}, "executable": "/usr/bin/node",
                       "restartAvailable": True, "argv": ["node", str(entry), "dev", "-p", "6006"]}
            key, label = helper.native_service(process)
            self.assertTrue(key.startswith("native:"))
            self.assertEqual(label, "storybook")
            process["argv"] = ["node", str(entry), "dev", "--port=6007"]
            self.assertEqual(helper.native_service(process)[0], key)
            process["argv"].extend(["--config-dir", "other"])
            self.assertNotEqual(helper.native_service(process)[0], key)
            process["restartAvailable"] = False
            self.assertEqual(helper.native_service(process), ("", ""))

    def test_command_recovery_preserves_verified_interpreter_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            interpreter = Path(directory) / "python"
            interpreter.symlink_to(sys.executable)
            for command, search_path in ((str(interpreter), os.defpath), ("./python", os.defpath), ("python", ".")):
                with self.subTest(command=command):
                    recovered = helper.validate_restart_command(
                        [command, "-c", "pass"], {"PATH": search_path}, directory, os.path.realpath(sys.executable)
                    )
                    self.assertEqual(Path(recovered[0]).parent, Path(directory))
                    self.assertTrue(Path(recovered[0]).is_symlink())
                    self.assertEqual(recovered[1:], ["-c", "pass"])

    def test_discovery_never_samples_resources(self):
        with mock.patch.object(sampling, "read_process_memory") as memory, \
                mock.patch.object(sampling, "read_system_memory") as system, \
                mock.patch.object(sampling, "inspect_container_resources") as containers, redirect_stdout(io.StringIO()) as output:
            self.assertEqual(helper.main(["inspect", "--pids", str(os.getpid()), "--uid", str(os.geteuid())]), 0)
        memory.assert_not_called()
        system.assert_not_called()
        containers.assert_not_called()
        payload = json.loads(output.getvalue())
        self.assertNotIn("memoryBytes", payload["processes"][0])
        self.assertNotIn("cpuSeconds", payload["processes"][0])
        self.assertNotIn("systemMemory", payload)
        self.assertNotIn("containers", payload)

    def test_resource_samples_do_not_recover_commands_or_projects(self):
        pid = os.getpid()
        with mock.patch.object(helper, "inspect_process", side_effect=AssertionError("expensive discovery")), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(helper.main(["resources", "--pids", f"{pid},{pid}", "--uid", str(os.geteuid())]), 0)
        samples = json.loads(output.getvalue())["processes"]
        self.assertEqual(len(samples), 1)
        self.assertGreater(samples[0]["memoryBytes"], 0)
        self.assertGreater(samples[0]["startTime"], 0)
        self.assertGreaterEqual(samples[0]["cpuSeconds"], 0)
        self.assertGreater(samples[0]["sampledAt"], 0)
        self.assertEqual(sampling.sample_process_resources([os.getpid()], os.geteuid() + 1), [])

    def test_cpu_uses_process_user_and_system_ticks_in_seconds(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            # Ignore child CPU fields and parentheses inside the command name.
            (directory / "stat").write_text("123 (app ) web) S " + "0 " * 10 + "150 100 900 800 0 0 0 0 777")
            with mock.patch.object(sampling, "proc_directory", return_value=directory), \
                    mock.patch.object(sampling.os, "sysconf", return_value=250), \
                    mock.patch.object(sampling.time, "monotonic", return_value=42.5):
                sample, = sampling.sample_process_resources([123], os.geteuid())
            self.assertEqual(sample["startTime"], 777)
            self.assertEqual(sample["cpuSeconds"], 1)
            self.assertEqual(sample["sampledAt"], 42.5)
            self.assertEqual(sample["memoryBytes"], -1)

    def test_resource_samples_discard_identity_changes_during_read(self):
        with mock.patch.object(sampling, "read_process_stat", side_effect=[
            sampling.ProcessStat(1, 0), sampling.ProcessStat(2, 1)
        ]):
            self.assertEqual(sampling.sample_process_resources([os.getpid()], os.geteuid()), [])

    def test_inspects_owned_process_metadata_and_identity(self):
        process = helper.inspect_process(os.getpid(), os.geteuid())

        self.assertIsNotNone(process)
        self.assertEqual(process["pid"], os.getpid())
        self.assertEqual(process["uid"], os.geteuid())
        self.assertGreater(process["startTime"], 0)
        self.assertTrue(process["command"])
        self.assertTrue(process["cwd"])

    def test_ignores_process_owned_by_another_uid(self):
        self.assertIsNone(helper.inspect_process(os.getpid(), os.geteuid() + 1))

    def test_inspection_deduplicates_valid_process_ids(self):
        self.assertEqual(helper.comma_separated_pids("12,bad,0,12,34"), [12, 12, 34])
        inspected = helper.inspect_processes([os.getpid(), os.getpid()], os.geteuid())
        self.assertEqual(len(inspected), 1)

    def test_recovery_preserves_empty_arguments_and_non_utf8_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cmdline"
            raw = b"node\0server.js\0\0last\xff\0"
            path.write_bytes(raw)
            arguments = helper.read_null_separated(path, errors="surrogateescape")
            self.assertEqual(arguments[:3], ["node", "server.js", ""])
            self.assertEqual(b"\0".join(value.encode(errors="surrogateescape") for value in arguments) + b"\0", raw)

    def test_wildcard_readiness_uses_loopback_instead_of_an_unowned_url_host(self):
        with mock.patch.object(helper, "listening_endpoints", return_value={("0.0.0.0", 3000)}):
            self.assertEqual(helper.owned_probe_host(Path("/proc/fixture"), ("http", "192.0.2.123", 3000)), "127.0.0.1")
        with mock.patch.object(helper, "listening_endpoints", return_value={("::", 3000)}):
            self.assertEqual(helper.owned_probe_host(Path("/proc/fixture"), ("https", "2001:db8::123", 3000)), "::1")

    def test_parses_docker_memory_units(self):
        self.assertEqual(sampling.parse_docker_memory("1.5GiB / 4GiB"), 1610612736)
        self.assertEqual(sampling.parse_docker_memory("100MiB / 4GiB"), 104857600)
        self.assertEqual(sampling.parse_docker_memory("12.5MB / 1GB"), 12500000)
        self.assertEqual(sampling.parse_docker_memory("unavailable"), -1)
        self.assertEqual(sampling.parse_docker_memory("1..2 MiB"), -1)
        self.assertEqual(sampling.parse_docker_memory("9" * 400 + " GiB"), -1)

    def test_reads_total_and_available_system_ram(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "meminfo"
            path.write_text("MemTotal:       16384 kB\nMemFree: 1024 kB\nMemAvailable: 4096 kB\n")
            self.assertEqual(sampling.read_system_memory(path), {
                "totalBytes": 16384 * 1024, "availableBytes": 4096 * 1024
            })
            path.write_text("MemTotal: 10 kB\nMemAvailable: 11 kB\n")
            self.assertEqual(sampling.read_system_memory(path), {
                "totalBytes": -1, "availableBytes": -1
            })

    def test_system_cpu_counts_online_cpus_and_excludes_duplicate_guest_ticks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stat"
            path.write_text("cpu  10 5 15 50 10 2 3 5 6 3\ncpu0 1 2 3\ncpu7 4 5 6\nintr 7\n")
            self.assertEqual(sampling.read_system_cpu(path), {"cores": 2, "totalTicks": 100, "idleTicks": 60})
            for invalid in ("", "cpu  1 2 3\n", "cpu  10 5 15 50 10 2 3 5\n", "cpu  1 2 x 4 5 6 7 8\ncpu0 1\n"):
                path.write_text(invalid)
                self.assertEqual(sampling.read_system_cpu(path), {})
            self.assertEqual(sampling.read_system_cpu(path.parent / "missing"), {})

    def test_docker_only_sampling_skips_system_cpu(self):
        with mock.patch.object(sampling, "read_system_cpu") as cpu, redirect_stdout(io.StringIO()) as output:
            self.assertEqual(helper.main(["resources", "--no-system", "--pids", "", "--uid", str(os.geteuid())]), 0)
        cpu.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["systemCpu"], {})

    def test_docker_cpu_distinguishes_idle_and_unavailable(self):
        self.assertEqual(sampling.parse_docker_cpu(" 0.00% "), 0)
        for value in ("--", "NaN%", "-2%", "123", "1.2.3%", "9" * 400 + "%"):
            self.assertEqual(sampling.parse_docker_cpu(value), -1)

    @mock.patch.object(sampling.time, "monotonic", return_value=42.5)
    def test_container_stats_are_batched_and_fail_open(self, _clock):
        result = subprocess.CompletedProcess([], 0, "abc123def456\t24MiB / 1GiB\t157.25%\n", "")
        with mock.patch.object(sampling.subprocess, "run", return_value=result) as run:
            self.assertEqual(sampling.inspect_container_resources(["abc123def456", "abc123def456"]), {
                "abc123def456": {"sampledAt": 42.5, "memoryBytes": 25165824, "cpuPercent": 157.25}
            })
            run.assert_called_once()
            self.assertIn("{{.CPUPerc}}", run.call_args.args[0][4])
            self.assertEqual(run.call_args.args[0][-1], "abc123def456")
        with mock.patch.object(sampling.subprocess, "run", side_effect=subprocess.TimeoutExpired("docker", 3)):
            self.assertEqual(sampling.inspect_container_resources(["abc123def456"]), {})

        ids = [f"{index:012x}" for index in range(150)]
        def stats_for_batch(command, **_kwargs):
            output = "".join(f"{container_id}\t1MiB / 2GiB\n" for container_id in command[5:])
            return subprocess.CompletedProcess(command, 0, output, "")

        with mock.patch.object(sampling.subprocess, "run", side_effect=stats_for_batch) as run:
            resources = sampling.inspect_container_resources(ids)
            self.assertEqual(len(resources), 150)
            self.assertEqual(resources[ids[-1]], {"sampledAt": 42.5, "memoryBytes": 1048576, "cpuPercent": -1})
            self.assertEqual([len(call.args[0]) - 5 for call in run.call_args_list], [128, 22])


class ProcessActionTests(unittest.TestCase):
    def setUp(self):
        self.child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 2
        while not Path(f"/proc/{self.child.pid}/stat").exists():
            if time.monotonic() > deadline:
                self.fail("test child did not start")
            time.sleep(0.01)
        self.start_time = sampling.read_process_stat(self.child.pid).start_time
        self.restarted = None
        self.collector = None
        self.state_directory = tempfile.TemporaryDirectory()

    def start_http_server(self, *, interpreter=sys.executable, prelude=""):
        self.child.kill()
        self.child.wait(timeout=2)
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            self.port = reservation.getsockname()[1]
        self.script = Path(self.state_directory.name) / "server.py"
        self.script.write_text(
            prelude +
            "import sys\nfrom http.server import HTTPServer, BaseHTTPRequestHandler\n"
            "class Handler(BaseHTTPRequestHandler):\n"
            " def do_GET(self):\n  self.send_response(204 if self.path == '/health' else 404)\n  self.end_headers()\n"
            " def do_HEAD(self):\n  self.send_response(404)\n  self.end_headers()\n"
            "server = HTTPServer(('127.0.0.1', int(sys.argv[1])), Handler)\n"
            "print('ready', flush=True)\nserver.serve_forever()\n"
        )
        self.child = subprocess.Popen(
            [interpreter, str(self.script), str(self.port)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True,
        )
        self.assertEqual(self.child.stdout.readline().strip(), "ready")
        self.start_time = sampling.read_process_stat(self.child.pid).start_time
        self.url = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait(timeout=2)
        if self.child.stdout:
            self.child.stdout.close()
        if self.restarted and self.restarted.poll() is None:
            self.restarted.kill()
        if self.restarted:
            self.restarted.wait(timeout=2)
        if self.collector:
            self.collector.wait(timeout=2)
        self.state_directory.cleanup()

    def test_rejects_stale_process_identity(self):
        with self.assertRaisesRegex(helper.LocalhostError, "process changed"):
            helper.signal_process(self.child.pid, self.start_time + 1)
        self.assertIsNone(self.child.poll())

    def test_signals_verified_user_owned_process(self):
        helper.signal_process(self.child.pid, self.start_time)
        self.child.wait(timeout=2)
        self.assertIsNotNone(self.child.returncode)

    def test_restarts_with_recovered_process_context(self):
        self.start_http_server()
        state_root = Path(self.state_directory.name) / "omarchy" / "localhost"
        state_root.mkdir(parents=True)
        for stamp in range(helper.MAX_RESTART_LOGS):
            (state_root / f"restart-{stamp:019d}.log").write_text("old log")

        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}):
            server = helper.restart_process(
                self.child.pid, self.start_time, self.url
            )
        self.restarted, self.collector, log_path = server.process, server.collector, server.log_path
        self.child.wait(timeout=2)

        self.assertGreater(self.restarted.pid, 1)
        self.assertTrue(Path(f"/proc/{self.restarted.pid}").exists())
        self.assertTrue(log_path.parent.is_dir())
        self.assertEqual(len(list(state_root.glob("restart-*.log"))), helper.MAX_RESTART_LOGS)
        self.assertFalse((state_root / f"restart-{0:019d}.log").exists())
        self.assertEqual(log_path.stat().st_mode & 0o777, 0o600)
        self.assertIn(("127.0.0.1", self.port), helper.listening_endpoints(Path(f"/proc/{self.restarted.pid}")))

    def test_restart_preserves_virtualenv_dependencies(self):
        environment = Path(self.state_directory.name) / "venv"
        venv.EnvBuilder(with_pip=False, symlinks=True).create(environment)
        interpreter = environment / "bin" / "python"
        site_packages = Path(subprocess.check_output(
            [str(interpreter), "-c", 'import sysconfig; print(sysconfig.get_path("purelib"))'], text=True
        ).strip())
        (site_packages / "restart_fixture_dependency.py").write_text("VALUE = 42\n")
        self.start_http_server(interpreter=str(interpreter), prelude="import restart_fixture_dependency\n")
        self.assertTrue(helper.inspect_process(self.child.pid, os.geteuid())["restartAvailable"])

        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}):
            server = helper.restart_process(self.child.pid, self.start_time, self.url)
        self.restarted, self.collector = server.process, server.collector

        self.child.wait(timeout=2)
        self.assertIsNone(self.restarted.poll())
        self.assertEqual(helper.read_null_separated(Path(f"/proc/{self.restarted.pid}/cmdline"))[0], str(interpreter))
        self.assertIn(("127.0.0.1", self.port), helper.listening_endpoints(Path(f"/proc/{self.restarted.pid}")))

    def test_log_directory_failure_preserves_original_server(self):
        self.start_http_server()
        blocked = Path(self.state_directory.name) / "blocked"
        blocked.write_text("a file cannot be a state directory")
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(blocked)}):
            with self.assertRaisesRegex(helper.LocalhostError, "prepare the restart log"):
                helper.restart_process(self.child.pid, self.start_time, self.url)
        self.assertIsNone(self.child.poll())
        self.assertIn(("127.0.0.1", self.port), helper.listening_endpoints(Path(f"/proc/{self.child.pid}")))

    def test_log_open_failure_preserves_original_server(self):
        self.start_http_server()
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}):
            with mock.patch.object(helper.os, "open", side_effect=PermissionError("unwritable log")):
                with self.assertRaisesRegex(helper.LocalhostError, "prepare the restart log"):
                    helper.restart_process(self.child.pid, self.start_time, self.url)
        self.assertIsNone(self.child.poll())

    def test_collector_preflight_failure_preserves_original_server(self):
        self.start_http_server()
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}), \
                mock.patch.object(helper, "start_log_relay", side_effect=helper.LocalhostError("collector startup failed")):
            with self.assertRaisesRegex(helper.LocalhostError, "collector startup failed"):
                helper.restart_process(self.child.pid, self.start_time, self.url)
        self.assertIsNone(self.child.poll())

    def test_logs_stay_bounded_after_the_action_helper_exits(self):
        self.start_http_server()
        noise = (
            "import threading,time\n"
            "def noisy():\n"
            " i = 0\n while True:\n"
            "  print('entry-' + str(i) + ' ' + 'x'*32700, flush=True)\n"
            "  i += 1\n  time.sleep(0.01)\n"
            "threading.Thread(target=noisy, daemon=True).start()\n"
        )
        self.script.write_text(noise + self.script.read_text())
        environment = dict(os.environ, XDG_STATE_HOME=self.state_directory.name)
        result = subprocess.run([sys.executable, helper.__file__, "process-action", "--action", "restart",
                                 "--pid", str(self.child.pid), "--start-time", str(self.start_time), "--url", self.url],
                                env=environment, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        replacement_pid = payload["pid"]
        identity = sampling.read_process_stat(replacement_pid).start_time
        try:
            log_path = Path(payload["log"])
            initial = log_path.stat().st_mtime_ns
            deadline = time.monotonic() + 1.2
            while time.monotonic() < deadline:
                self.assertLessEqual(log_path.stat().st_size, helper.MAX_RESTART_LOG_BYTES)
                time.sleep(0.02)
            self.assertGreater(log_path.stat().st_mtime_ns, initial)
            self.assertIn("entry-", log_path.read_text())
        finally:
            helper.signal_process(replacement_pid, identity, force=True)

    def test_changed_launch_context_preserves_server_and_closes_collector(self):
        self.start_http_server()
        context = helper.read_restart_context(Path(f"/proc/{self.child.pid}"))
        collectors = []
        prepare = helper.start_log_relay

        def prepared(log_fd):
            collector, output_fd = prepare(log_fd)
            collectors.append(collector)
            return collector, output_fd

        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}), \
                mock.patch.object(helper, "start_log_relay", side_effect=prepared), \
                mock.patch.object(helper, "read_restart_context", side_effect=[context, helper.LocalhostError("launch context changed")]):
            with self.assertRaisesRegex(helper.LocalhostError, "launch context changed"):
                helper.restart_process(self.child.pid, self.start_time, self.url)
        self.assertIsNone(self.child.poll())
        self.assertEqual(len(collectors), 1)
        self.assertIsNotNone(collectors[0].poll())

    def test_launch_error_after_stop_is_saved_in_restart_log(self):
        cwd = Path(self.state_directory.name) / "launch-dir"
        cwd.mkdir()
        self.start_http_server(prelude=f"import os\nos.chdir({str(cwd)!r})\n")
        stop = helper.stop_process_handle

        def stop_then_remove_directory(handle, pid):
            stop(handle, pid)
            cwd.rmdir()

        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}), \
                mock.patch.object(helper, "stop_process_handle", side_effect=stop_then_remove_directory):
            with self.assertRaisesRegex(helper.LocalhostError, "Could not restart the server") as raised:
                helper.restart_process(self.child.pid, self.start_time, self.url)
        self.assertEqual(raised.exception.log_path.read_text().strip(), str(raised.exception))

    def test_missing_entry_point_disables_restart_and_preserves_original(self):
        self.start_http_server()
        self.script.unlink()
        process = helper.inspect_process(self.child.pid, os.geteuid())
        self.assertFalse(process["restartAvailable"])
        with self.assertRaisesRegex(helper.LocalhostError, "entry point cannot be verified"):
            helper.restart_process(self.child.pid, self.start_time, self.url)
        self.assertIsNone(self.child.poll())

    def test_unlinked_working_directory_is_detected_even_if_the_path_is_reused(self):
        cwd = Path(self.state_directory.name) / "feature (deleted)"
        cwd.mkdir()
        fixture = Path(__file__).with_name("http_fixture.py").resolve()
        with subprocess.Popen([sys.executable, str(fixture)], cwd=cwd, stdout=subprocess.PIPE, text=True) as server:
            try:
                port, _ = json.loads(server.stdout.readline())
                live = helper.inspect_process(server.pid, os.geteuid())
                self.assertFalse(live["cwdDeleted"])
                cwd.rmdir()
                cwd.mkdir()
                Path(str(cwd) + " (deleted)").mkdir()
                (cwd / "package.json").write_text('{"name":"new-checkout"}')
                deleted, = helper.inspect_processes([server.pid], os.geteuid())
                self.assertTrue(deleted["cwdDeleted"])
                self.assertEqual(deleted["cwd"], str(cwd))
                self.assertEqual(deleted["project"], {})
                self.assertFalse(deleted["restartAvailable"])
                with self.assertRaisesRegex(helper.LocalhostError, "working directory was deleted"):
                    helper.restart_process(server.pid, live["startTime"], f"http://localhost:{port}")
                self.assertIn(("127.0.0.1", port), helper.listening_endpoints(Path(f"/proc/{server.pid}")))
                helper.signal_process(server.pid, live["startTime"])
                server.wait(timeout=3)
            finally:
                if server.poll() is None:
                    server.kill()

    @unittest.skipUnless(shutil.which("node"), "requires Node for the rewritten-title fixture")
    def test_rewritten_node_title_disables_restart_without_stopping_server(self):
        self.child.kill()
        self.child.wait(timeout=2)
        self.child = subprocess.Popen(
            ["node", "-e", "process.title = 'next-server (v15.0.0)'; console.log('ready'); setInterval(() => {}, 1000)"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        self.assertEqual(self.child.stdout.readline().strip(), "ready")
        self.start_time = sampling.read_process_stat(self.child.pid).start_time
        process = helper.inspect_process(self.child.pid, os.geteuid())
        self.assertIn("next-server", process["command"])
        self.assertFalse(process["restartAvailable"])
        with self.assertRaisesRegex(helper.LocalhostError, "rewritten process title"):
            helper.restart_process(self.child.pid, self.start_time, "http://localhost:3000")
        self.assertIsNone(self.child.poll())

    def test_replacement_exit_is_reported_as_failure_with_log(self):
        self.start_http_server()
        self.script.write_text("import sys\nprint('startup failed', flush=True)\nsys.exit(7)\n")
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}), redirect_stdout(io.StringIO()) as output:
            status = helper.main(["process-action", "--action", "restart", "--pid", str(self.child.pid),
                                  "--start-time", str(self.start_time), "--url", self.url])
        self.assertEqual(status, 1)
        failure = json.loads(output.getvalue())
        self.assertIn("replacement exited with status 7", failure["error"])
        self.child.wait(timeout=2)
        logs = list((Path(self.state_directory.name) / "omarchy" / "localhost").glob("restart-*.log"))
        self.assertEqual(len(logs), 1)
        self.assertEqual(Path(failure["log"]), logs[0])
        self.assertIn("startup failed", logs[0].read_text())

    def test_invalid_readiness_url_preserves_original(self):
        for url in ("", "ftp://localhost:3000", "http://user:pass@localhost:3000", "http://localhost:3000/path", "http://localhost:0", "http://example.com:3000"):
            with self.assertRaisesRegex(helper.LocalhostError, "HTTP or HTTPS URL"):
                helper.restart_process(self.child.pid, self.start_time, url)
        self.assertIsNone(self.child.poll())

    def test_wrong_listening_address_preserves_original(self):
        self.start_http_server()
        with self.assertRaisesRegex(helper.LocalhostError, "original process no longer owns"):
            helper.restart_process(self.child.pid, self.start_time, f"http://127.0.0.2:{self.port}")
        self.assertIsNone(self.child.poll())

    def test_delayed_replacement_waits_for_http_readiness(self):
        self.start_http_server()
        self.script.write_text("import time\ntime.sleep(0.3)\n" + self.script.read_text())
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}):
            server = helper.restart_process(self.child.pid, self.start_time, self.url, probe_target="/health")
        self.restarted, self.collector = server.process, server.collector
        self.assertIn(("127.0.0.1", self.port), helper.listening_endpoints(Path(f"/proc/{self.restarted.pid}")))
        log = server.log_path.read_text()
        self.assertIn('"GET /health HTTP/1.1" 204', log)
        self.assertNotIn('"HEAD / HTTP/1.1"', log)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            connection.request("HEAD", "/")
            self.assertEqual(connection.getresponse().status, 404)
        finally:
            connection.close()

    def test_restart_recovers_when_learned_target_drops_the_connection(self):
        self.start_http_server()
        self.script.write_text(self.script.read_text().replace(
            "self.send_response(204 if self.path == '/health' else 404)", "return"
        ))
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state_directory.name}):
            server = helper.restart_process(self.child.pid, self.start_time, self.url, probe_target="/health")
        self.restarted, self.collector = server.process, server.collector
        self.assertIn('"HEAD / HTTP/1.1" 404', server.log_path.read_text())

    def test_other_process_http_response_cannot_make_replacement_ready(self):
        self.start_http_server()
        self.restarted = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        with self.assertRaisesRegex(helper.LocalhostError, "did not become HTTP-ready") as failure:
            server = helper.RestartedServer(self.restarted, Path("fixture.log"), None)
            helper.wait_for_restart_ready(server, helper.restart_endpoint(self.url), timeout=0.2)
        self.assertEqual(failure.exception.log_path, server.log_path)

    def test_handle_is_acquired_before_verification_and_used_for_signal(self):
        events = []
        with mock.patch.object(helper.os, "pidfd_open", side_effect=lambda pid: events.append("open") or 1234), \
                mock.patch.object(helper, "verified_process_directory", side_effect=lambda *args: events.append("verify") or Path("/proc/fixture")), \
                mock.patch.object(helper.signal, "pidfd_send_signal", side_effect=lambda *args: events.append("signal")) as send, \
                mock.patch.object(helper.os, "kill") as kill, \
                mock.patch.object(helper.os, "close") as close:
            helper.signal_process(self.child.pid, self.start_time, force=True)
        self.assertEqual(events, ["open", "verify", "signal"])
        send.assert_called_once_with(1234, signal.SIGKILL)
        close.assert_called_once_with(1234)
        kill.assert_not_called()

    def test_handle_is_closed_when_identity_verification_fails(self):
        with mock.patch.object(helper.os, "pidfd_open", return_value=1234), \
                mock.patch.object(helper.os, "close") as close, \
                mock.patch.object(helper.signal, "pidfd_send_signal") as send:
            with self.assertRaisesRegex(helper.LocalhostError, "process changed"):
                helper.signal_process(self.child.pid, self.start_time + 1)
        close.assert_called_once_with(1234)
        send.assert_not_called()

    def test_unavailable_pidfd_fails_without_falling_back_to_pid_signal(self):
        with mock.patch.object(helper.os, "pidfd_open", side_effect=OSError("not supported")), \
                mock.patch.object(helper.os, "kill") as kill:
            with self.assertRaisesRegex(helper.LocalhostError, "process handle"):
                helper.signal_process(self.child.pid, self.start_time)
        kill.assert_not_called()
        self.assertIsNone(self.child.poll())

    def test_offers_force_stop_only_after_graceful_stop_fails(self):
        self.child.kill()
        self.child.wait(timeout=2)
        self.child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); time.sleep(60)",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.assertEqual(self.child.stdout.readline().strip(), "ready")
        self.start_time = sampling.read_process_stat(self.child.pid).start_time

        with redirect_stdout(io.StringIO()) as output:
            status = helper.main(["process-action", "--action", "stop", "--pid", str(self.child.pid),
                                  "--start-time", str(self.start_time)])
        self.assertEqual(status, 1)
        payload = json.loads(output.getvalue())
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["forceStopAvailable"])
        self.assertIn("did not stop cleanly", payload["error"])
        self.assertIsNone(self.child.poll())

        helper.signal_process(self.child.pid, self.start_time, force=True)
        self.child.wait(timeout=2)
        self.assertIsNotNone(self.child.returncode)


class RestartLogTests(unittest.TestCase):
    def test_caps_each_write_and_retains_recent_output(self):
        with tempfile.NamedTemporaryFile(buffering=0) as log:
            for index in range(100):
                chunk = f"entry-{index:03d} ".encode() * 8
                helper.write_bounded_log(log.fileno(), chunk, limit=128)
                self.assertLessEqual(os.fstat(log.fileno()).st_size, 128)
                log.seek(0)
                self.assertTrue(log.read().endswith(chunk))
            helper.write_bounded_log(log.fileno(), b"z" * 500, limit=128)
            log.seek(0)
            self.assertEqual(log.read(), b"z" * 128)

    def test_pruned_active_logs_are_drained_without_filling_deleted_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "restart.log"
            with path.open("w+b") as log:
                helper.write_bounded_log(log.fileno(), b"previous output")
                path.unlink()
                helper.write_bounded_log(log.fileno(), b"new output")
                self.assertEqual(os.fstat(log.fileno()).st_size, 0)

    def test_prunes_old_restart_logs_keeping_the_newest(self):
        with tempfile.TemporaryDirectory() as directory:
            state_root = Path(directory)
            for stamp in range(15):
                (state_root / f"restart-{stamp:019d}.log").write_text("log")

            helper.prune_restart_logs(state_root)

            remaining = sorted(path.name for path in state_root.glob("restart-*.log"))
            self.assertEqual(len(remaining), helper.MAX_RESTART_LOGS)
            self.assertEqual(remaining[0], f"restart-{5:019d}.log")
            self.assertEqual(remaining[-1], f"restart-{14:019d}.log")

    def test_tolerates_a_missing_state_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "omarchy" / "localhost"
            helper.prune_restart_logs(missing)
            self.assertFalse(missing.exists())


class DockerDiscoveryTests(unittest.TestCase):
    def discover(self, script=None):
        with tempfile.TemporaryDirectory() as directory:
            if script is not None:
                docker = Path(directory) / "docker"
                docker.write_text(f"#!{sys.executable}\nimport os, sys, time\n" + script)
                docker.chmod(0o755)
            return subprocess.run(
                [sys.executable, helper.__file__, "discover-docker"],
                env={**os.environ, "PATH": directory}, capture_output=True, timeout=6,
            )

    def test_exact_limit_is_complete(self):
        limit = helper.MAX_DOCKER_INVENTORY_BYTES
        result = self.discover(
            "assert sys.argv[1:4] == ['ps', '--all', '--format']\n"
            f"print('x' * {limit - 1})"
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'x' * (limit - 1) + b'\n')
        self.assertEqual(result.stderr, b'')

    def test_overflow_keeps_complete_rows_and_stops_the_producer(self):
        row = b'["abc","web","image","8080->80/tcp","","",""]\n'
        result = self.discover(f"os.write(1, {row!r})\nwhile True: os.write(1, b'x' * 16384)")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, row)
        self.assertIn(b"incomplete", result.stderr)

    def test_daemon_error_is_bounded_and_discards_partial_inventory(self):
        result = self.discover("os.write(1, b'partial'); os.write(2, b'x' * 100000); sys.exit(1)")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertEqual(result.stderr, b'x' * 4096)

    def test_missing_and_stalled_docker(self):
        self.assertEqual(self.discover().returncode, 127)
        result = self.discover("os.write(1, b'partial'); time.sleep(30)")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertIn(b"timed out", result.stderr)


class CaddyDiscoveryTests(unittest.TestCase):
    @staticmethod
    def autosave(data, member_type=tarfile.REGTYPE):
        output = io.BytesIO()
        with tarfile.open(fileobj=output, mode="w") as archive:
            member = tarfile.TarInfo("autosave.json")
            member.type = member_type
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        return output.getvalue()

    def test_proxies_share_inventory_within_each_scan(self):
        proxy_ids = ["a" * 64, "b" * 64]
        app_id = "c" * 64
        proxies = "\n".join(json.dumps([proxy, "caddy", ["run"], "/proxy", {}]) for proxy in proxy_ids)
        endpoints = "\n".join(
            json.dumps([container, name, True, {"network": {"Aliases": [name]}}, "", ""])
            for container, name in zip([*proxy_ids, app_id], ["proxy-a", "proxy-b", "backend"])
        )
        config = json.dumps({"apps": {"http": {"servers": {"web": {
            "listen": [":80"], "routes": [{"match": [{"host": ["app.localhost"]}],
                "handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": "backend:3000"}]}]}],
        }}}}})
        archive = self.autosave(config.encode())
        scan = [proxies.encode(), archive, " ".join([*proxy_ids, app_id]).encode(), endpoints.encode(), archive]
        with mock.patch.object(helper, "bounded_output", side_effect=[
            (0, output, b"", False) for output in scan * 2
        ]) as docker:
            for _ in range(2):
                result = helper.discover_sites(proxy_ids)
                self.assertEqual([result[proxy][80][0]["backend"]["containerId"] for proxy in proxy_ids],
                                 [app_id[:12], app_id[:12]])
        self.assertEqual([call.args[0][1] for call in docker.call_args_list],
                         ["inspect", "cp", "ps", "inspect", "cp"] * 2)

    def test_reads_persisted_sites_without_running_container_commands(self):
        proxy_id = "a" * 64
        worker_id = "b" * 64
        flaky_id = "c" * 64
        inventory = b"\n".join(
            json.dumps([*row, "/container", {}]).encode()
            for row in [
                [proxy_id, "/entrypoint.sh", ["caddy", "run", "--resume"]],
                [worker_id, "bundle", ["exec", "rails", "server"]],
                [flaky_id, "/sbin/docker-init", ["--", "caddy", "run", "-c", "/etc/caddy/Caddyfile"]],
            ]
        )
        config = json.dumps({"apps": {"http": {"servers": {
            "http": {"listen": [":80"], "routes": [{"match": [
                {"host": ["WWW.localhost", "cms.localhost", "*.localhost", "public.example", "<img>.localhost"]},
            ]}]},
            "tls": {"listen": ["[::]:8443"], "routes": [{"match": [{"host": ["secure.localhost"]}]}]},
        }}}}).encode()
        with mock.patch.object(helper, "bounded_output", side_effect=[
            (0, inventory, b"", False),
            (0, self.autosave(config), b"", False),
            (1, b"", b"starting", False),
        ]) as docker:
            result = helper.discover_sites([proxy_id[:12], worker_id[:12], flaky_id[:12]])
        self.assertEqual(result, {
            proxy_id[:12]: {80: ["cms.localhost", "www.localhost"], 8443: ["secure.localhost"]},
            worker_id[:12]: {},
        })
        self.assertEqual([call.args[0] for call in docker.call_args_list[1:]], [
            ["docker", "cp", f"{proxy_id}:/config/caddy/autosave.json", "-"],
            ["docker", "cp", f"{flaky_id}:/config/caddy/autosave.json", "-"],
        ])

    def test_skips_unsupported_autosaves_without_falling_back_to_exec(self):
        proxy_id = "a" * 64
        inventory = json.dumps([proxy_id, "caddy", ["run"], "/proxy", {}]).encode()
        for data, truncated in [(self.autosave(b"{}", tarfile.SYMTYPE), False),
                                (b"invalid tar", False), (self.autosave(b"{}"), True)]:
            with self.subTest(truncated=truncated, length=len(data)):
                with mock.patch.object(helper, "bounded_output", side_effect=[
                    (0, inventory, b"", False), (0, data, b"", truncated)
                ]) as docker:
                    self.assertEqual(helper.discover_sites([proxy_id]), {})
                self.assertEqual([call.args[0][1] for call in docker.call_args_list], ["inspect", "cp"])


class DockerActionTests(unittest.TestCase):
    def test_rejects_invalid_container_id_before_running_docker(self):
        with mock.patch.object(helper, "run_command") as run:
            with self.assertRaisesRegex(helper.LocalhostError, "Invalid Docker"):
                helper.docker_action("not-a-container", "stop")
            run.assert_not_called()

    def test_verifies_container_before_stopping_it(self):
        container_id = "a" * 12
        responses = [
            subprocess.CompletedProcess([], 0, container_id + "f" * 52 + "\n", ""),
            subprocess.CompletedProcess([], 0, "", ""),
        ]
        with mock.patch.object(helper, "run_command", side_effect=responses) as run:
            helper.docker_action(container_id, "stop")

        self.assertEqual(run.call_args_list[0].args[0], ["docker", "ps", "-q", "--no-trunc"])
        self.assertEqual(
            run.call_args_list[1].args[0],
            ["docker", "stop", "--time", "10", container_id + "f" * 52],
        )

    def test_refuses_container_that_is_no_longer_running(self):
        with mock.patch.object(
            helper,
            "run_command",
            return_value=subprocess.CompletedProcess([], 0, "b" * 64 + "\n", ""),
        ):
            with self.assertRaisesRegex(helper.LocalhostError, "no longer running"):
                helper.docker_action("a" * 12, "restart")


if __name__ == "__main__":
    unittest.main()

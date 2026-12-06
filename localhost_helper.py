#!/usr/bin/env python3
"""OS-facing process and Docker actions for the Localhost shell plugin.

The QML layer owns presentation and discovery orchestration. This helper keeps
the security-sensitive `/proc` checks and lifecycle actions in one testable
place. Docker discovery streams bounded inventory data back to QML.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Sequence

if TYPE_CHECKING:
    from project_metadata import ProjectInspector


CONTAINER_ID_RE = re.compile(r"^[0-9a-f]{12,64}$")
MAX_DOCKER_INVENTORY_BYTES = 256 * 1024
DOCKER_INVENTORY_FORMAT = (
    '[{{json .ID}},{{json .Names}},{{json .Image}},{{json .Ports}},'
    '{{json (.Label "com.docker.compose.project.working_dir")}},'
    '{{json (.Label "com.docker.compose.service")}},{{json (.Label "com.docker.compose.project")}},'
    '{{json .State}},{{json .Status}},{{json (.Label "com.docker.compose.depends_on")}},'
    '{{json (.Label "com.docker.compose.oneoff")}},{{json (.Label "com.docker.compose.container-number")}}]'
)
MAX_RESTART_LOGS = 10
MAX_RESTART_LOG_BYTES = 1024 * 1024
RESTART_READY_TIMEOUT = 10.0
PROBE_METHODS = {"/": "HEAD", "/health": "GET", "*": "OPTIONS"}


class LocalhostError(RuntimeError):
    """An expected failure that can be shown directly in the plugin UI."""

    def __init__(self, message: str, *, force_stop_available: bool = False, log_path: Path | None = None):
        super().__init__(message)
        self.force_stop_available = force_stop_available
        self.log_path = log_path


@dataclass(frozen=True)
class RestartedServer:
    process: subprocess.Popen[bytes]
    log_path: Path
    collector: subprocess.Popen[bytes] | None


def json_print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def proc_directory(pid: int) -> Path:
    return Path("/proc") / str(pid)


def read_process_stat(pid: int) -> tuple[str, int]:
    """Return Linux process state and start time from proc(5) stat fields."""

    try:
        raw = (proc_directory(pid) / "stat").read_text(errors="replace")
    except OSError as error:
        raise LocalhostError(f"PID {pid} is no longer running") from error

    closing = raw.rfind(")")
    fields = raw[closing + 2 :].split() if closing >= 0 else []
    # After removing PID and the parenthesized comm, state is field 3 and
    # starttime is field 22 (indices 0 and 19 in the remaining fields).
    if len(fields) <= 19:
        raise LocalhostError(f"Could not verify PID {pid}")
    try:
        return fields[0], int(fields[19])
    except ValueError as error:
        raise LocalhostError(f"Could not verify PID {pid}") from error


def read_null_separated(path: Path, *, errors: str = "replace") -> list[str]:
    try:
        values = path.read_bytes().split(b"\0")
    except OSError:
        return []
    if values and values[-1] == b"":
        values.pop()
    return [value.decode(errors=errors) for value in values]


def read_process_cwd(directory: Path) -> tuple[str, bool]:
    link = directory / "cwd"
    target = os.readlink(link)
    # Linux appends this suffix to unlinked paths. It is also a legal directory name.
    if target.endswith(" (deleted)") and link.stat().st_nlink == 0:
        return target.removesuffix(" (deleted)"), True
    return target, False


def inspect_process(
    pid: int,
    expected_uid: int,
) -> dict[str, Any] | None:
    directory = proc_directory(pid)
    try:
        uid = directory.stat().st_uid
    except OSError:
        return None
    if uid != expected_uid:
        return None

    try:
        _state, start_time = read_process_stat(pid)
    except LocalhostError:
        return None

    argv = read_null_separated(directory / "cmdline")
    try:
        cwd, cwd_deleted = read_process_cwd(directory)
    except OSError:
        cwd, cwd_deleted = "", False
    try:
        executable = os.readlink(directory / "exe")
    except OSError:
        executable = ""

    restart_reason = ""
    try:
        read_restart_context(directory)
    except LocalhostError as error:
        restart_reason = str(error)

    return {
        "pid": pid,
        "uid": uid,
        "command": shlex.join(argv),
        "argv": argv,
        "cwd": cwd,
        "cwdDeleted": cwd_deleted,
        "executable": executable,
        "startTime": start_time,
        "restartAvailable": not restart_reason,
        "restartReason": restart_reason,
    }


def read_process_memory(directory: Path) -> int:
    try:
        for line in (directory / "status").read_text(errors="replace").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass

    return -1


def sample_process_resources(pids: Sequence[int], expected_uid: int) -> list[dict[str, int]]:
    samples = []
    for pid in dict.fromkeys(pids):
        directory = proc_directory(pid)
        try:
            if directory.stat().st_uid != expected_uid:
                continue
            _state, start_time = read_process_stat(pid)
            memory = read_process_memory(directory)
            if directory.stat().st_uid != expected_uid or read_process_stat(pid)[1] != start_time:
                continue
        except (OSError, LocalhostError):
            continue
        samples.append({"pid": pid, "uid": expected_uid, "startTime": start_time, "memoryBytes": memory})
    return samples


def parse_docker_memory(value: str) -> int:
    """Convert the used half of Docker's human-readable MemUsage to bytes."""
    match = re.match(r"^\s*([\d.]+)\s*([KMGTPE]?i?B|B)\b", value, re.IGNORECASE)
    if not match:
        return -1
    unit = match.group(2).upper()
    power = "KMGTPE".find(unit[0]) + 1 if unit != "B" else 0
    base = 1024 if "I" in unit else 1000
    try:
        return round(float(match.group(1)) * base ** power)
    except (ValueError, OverflowError):
        return -1


def read_system_memory(meminfo_path: Path = Path("/proc/meminfo")) -> dict[str, int]:
    """Read physical RAM and the kernel's estimate of immediately available RAM."""
    values: dict[str, int] = {}
    try:
        for line in meminfo_path.read_text().splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[0] in {"MemTotal:", "MemAvailable:"} and fields[2] == "kB":
                values[fields[0]] = int(fields[1]) * 1024
    except (OSError, ValueError):
        return {"totalBytes": -1, "availableBytes": -1}
    total = values.get("MemTotal:", -1)
    available = values.get("MemAvailable:", -1)
    if total <= 0 or available < 0 or available > total:
        return {"totalBytes": -1, "availableBytes": -1}
    return {"totalBytes": total, "availableBytes": available}


def inspect_container_memory(container_ids: Sequence[str]) -> dict[str, int]:
    ids = list(dict.fromkeys(value for value in container_ids if CONTAINER_ID_RE.fullmatch(value)))
    if not ids:
        return {}
    memory = {}
    for offset in range(0, len(ids), 128):
        batch = ids[offset : offset + 128]
        try:
            result = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{.ID}}\t{{.MemUsage}}", *batch],
                check=False, capture_output=True, text=True, timeout=3,
            )
        except (subprocess.TimeoutExpired, OSError):
            continue
        if result.returncode != 0:
            continue
        for line in result.stdout.splitlines():
            fields = line.split("\t", 1)
            if len(fields) != 2:
                continue
            for container_id in batch:
                if container_id.startswith(fields[0]) or fields[0].startswith(container_id):
                    memory[container_id] = parse_docker_memory(fields[1])
                    break
    return memory


def inspect_processes(
    pids: Sequence[int],
    expected_uid: int,
    inspector: ProjectInspector | None = None,
) -> list[dict[str, Any]]:
    if inspector is None:
        from project_metadata import ProjectInspector

        inspector = ProjectInspector()
    processes = []
    for pid in dict.fromkeys(pids):
        process = inspect_process(pid, expected_uid)
        if process and process["cwd"] and process["command"]:
            process["project"] = {} if process["cwdDeleted"] else inspector.inspect(process["cwd"])
            process["serviceKey"], process["serviceEntry"] = native_service(process)
            processes.append(process)
    return processes


def native_service(process: dict) -> tuple[str, str]:
    """Identify a project-owned entry point. Keep command arguments out of saved settings."""
    argv = process["argv"]
    runtime = Path(process["executable"]).name
    if not process["restartAvailable"] or len(argv) < 2:
        return "", ""
    if runtime not in {"node", "nodejs", "bun"} and not re.fullmatch(r"python[\d.]*", runtime):
        return "", ""
    if argv[1].startswith("-"):
        return "", ""
    cwd = Path(process["cwd"])
    project_root = process["project"].get("root")
    if not project_root:
        return "", ""
    try:
        entry = (cwd / argv[1]).resolve(strict=True).relative_to(project_root)
    except (ValueError, OSError, RuntimeError):
        return "", ""
    # Use the package-relative CLI path across pnpm's versioned store directories.
    entry_path = re.sub(r"(^|/)node_modules/\.pnpm/[^/]+/node_modules/", r"\1node_modules/", str(entry))
    package = re.search(r"(?:^|/)node_modules/((?:@[^/]+/)?[^/]+)/[^/]", entry_path)
    label = package.group(1) if package else entry_path
    port_flags = {"--port"}
    if label in {"storybook", "@storybook/cli", "next", "astro"}:
        port_flags.add("-p")
    args = []
    i = 2
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            args.extend(argv[i:])
            break
        if arg in port_flags and i + 1 < len(argv) and argv[i + 1].isdecimal():
            i += 2
            continue
        if not re.fullmatch(r"--port=\d+", arg) and not ("-p" in port_flags and re.fullmatch(r"-p\d+", arg)):
            args.append(arg)
        i += 1
    import hashlib

    identity = json.dumps([str(cwd), runtime, entry_path, args]).encode()
    return "native:" + hashlib.sha256(identity).hexdigest(), label


def verified_process_directory(
    pid: int,
    expected_start_time: int,
) -> Path:
    if pid <= 1 or pid in {os.getpid(), os.getppid()}:
        raise LocalhostError("Refusing to signal this process")
    if expected_start_time <= 0:
        raise LocalhostError("The process identity is incomplete; refresh and try again")

    directory = proc_directory(pid)
    try:
        owner_uid = directory.stat().st_uid
    except OSError as error:
        raise LocalhostError(f"PID {pid} is no longer running") from error
    if owner_uid != os.geteuid():
        raise LocalhostError("Localhost only controls processes owned by your user")

    _state, current_start_time = read_process_stat(pid)
    if current_start_time != expected_start_time:
        raise LocalhostError("The process changed since it was discovered; refresh and try again")
    return directory


@contextmanager
def verified_process_handle(pid: int, expected_start_time: int):
    """Pin the process before checking /proc; never signal a bare, reusable PID."""
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        raise LocalhostError("Process actions require Linux pidfd support")
    try:
        handle = os.pidfd_open(pid)
    except ProcessLookupError as error:
        raise LocalhostError(f"PID {pid} is no longer running") from error
    except OSError as error:
        raise LocalhostError(f"Could not acquire a process handle for PID {pid}: {error}") from error
    try:
        directory = verified_process_directory(pid, expected_start_time)
        yield handle, directory
    finally:
        os.close(handle)


def send_process_signal(handle: int, pid: int, selected_signal: int) -> None:
    try:
        signal.pidfd_send_signal(handle, selected_signal)
    except ProcessLookupError as error:
        raise LocalhostError(f"PID {pid} is no longer running") from error
    except OSError as error:
        raise LocalhostError(f"Could not signal PID {pid}: {error}") from error


def wait_for_handle_exit(handle: int, timeout: float = 1.5) -> bool:
    poller = select.poll()
    poller.register(handle, select.POLLIN)
    return bool(poller.poll(round(timeout * 1000)))


def stop_process_handle(handle: int, pid: int, force: bool = False) -> None:
    send_process_signal(handle, pid, signal.SIGKILL if force else signal.SIGTERM)
    if not force and not wait_for_handle_exit(handle):
        raise LocalhostError("The server did not stop cleanly; use Force stop if needed", force_stop_available=True)


def signal_process(pid: int, expected_start_time: int, force: bool = False) -> None:
    with verified_process_handle(pid, expected_start_time) as (handle, _directory):
        stop_process_handle(handle, pid, force)


def read_restart_context(directory: Path) -> tuple[list[str], dict[str, str], str, str]:
    argv = read_null_separated(directory / "cmdline", errors="surrogateescape")
    if not argv:
        raise LocalhostError("Could not recover the server command")

    environment: dict[str, str] = {}
    for value in read_null_separated(directory / "environ", errors="surrogateescape"):
        if "=" in value:
            key, content = value.split("=", 1)
            if key:
                environment[key] = content
    if not environment:
        raise LocalhostError("Could not recover the server environment")

    try:
        cwd, deleted = read_process_cwd(directory)
    except OSError as error:
        raise LocalhostError("Could not recover the server directory") from error
    if deleted:
        raise LocalhostError("The server's working directory was deleted")
    try:
        executable = os.readlink(directory / "exe")
    except OSError as error:
        raise LocalhostError("Could not recover the server executable") from error
    argv = validate_restart_command(argv, environment, cwd, executable)
    return argv, environment, cwd, executable


def validate_restart_command(
    argv: list[str], environment: dict[str, str], cwd: str, executable: str,
) -> list[str]:
    """Reject rewritten titles instead of substituting an executable for argv[0]."""
    if not Path(cwd).is_dir() or not os.access(cwd, os.X_OK):
        raise LocalhostError("The server directory is no longer accessible")
    if not argv:
        raise LocalhostError("Could not recover the server command")
    command = argv[0]
    if "/" in command:
        resolved = command if os.path.isabs(command) else os.path.join(cwd, command)
    else:
        search_path = os.pathsep.join(
            entry if os.path.isabs(entry) else os.path.join(cwd, entry)
            for entry in environment.get("PATH", os.defpath).split(os.pathsep)
        )
        resolved = shutil.which(command, path=search_path) or ""
    try:
        matches = bool(resolved) and os.path.samefile(resolved, executable)
    except OSError:
        matches = False
    if not matches or not os.access(executable, os.X_OK):
        raise LocalhostError("Restart unavailable: the launch command cannot be recovered reliably (possibly a rewritten process title)")

    runtime = Path(executable).name
    python_runtime = bool(re.fullmatch(r"python(?:\d+(?:\.\d+)?)?", runtime))
    if runtime in {"node", "nodejs", "bun", "deno"} or python_runtime:
        arguments = argv[1:]
        # Only recover explicit entry points. Unknown runtime option layouts and
        # runtime-only titles are deliberately disabled rather than guessed.
        if not arguments:
            raise LocalhostError("Restart unavailable: the runtime entry point is missing")
        inline_modes = {"-c", "-m"} if python_runtime else {"-e", "--eval"}
        if arguments[0] in inline_modes:
            if len(arguments) < 2 or not arguments[1]:
                raise LocalhostError("Restart unavailable: the runtime entry point is missing")
        else:
            entry_point = arguments[1] if runtime == "deno" and arguments[0] == "run" and len(arguments) > 1 else arguments[0]
            path = Path(cwd) / entry_point
            if entry_point.startswith("-") or not path.is_file() or not os.access(path, os.R_OK):
                raise LocalhostError("Restart unavailable: the runtime entry point cannot be verified")
    # Keep the verified launch path: dereferencing a virtualenv's interpreter
    # symlink would switch Python to the system environment and lose its packages.
    return [resolved, *argv[1:]]


def listening_endpoints(directory: Path) -> set[tuple[str, int]]:
    """Find TCP listening sockets owned by this process, not another port user."""
    import socket

    inodes = set()
    try:
        for descriptor in (directory / "fd").iterdir():
            try:
                target = os.readlink(descriptor)
            except OSError:
                continue
            match = re.fullmatch(r"socket:\[(\d+)\]", target)
            if match:
                inodes.add(match.group(1))
    except OSError:
        return set()
    endpoints = set()
    for protocol in ("tcp", "tcp6"):
        try:
            lines = (directory / "net" / protocol).read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) > 9 and fields[3] == "0A" and fields[9] in inodes:
                raw_address, raw_port = fields[1].split(":")
                encoded = bytes.fromhex(raw_address)
                if sys.byteorder == "little":
                    encoded = b"".join(encoded[offset:offset + 4][::-1] for offset in range(0, len(encoded), 4))
                address = socket.inet_ntop(socket.AF_INET if protocol == "tcp" else socket.AF_INET6, encoded)
                endpoints.add((address, int(raw_port, 16)))
    return endpoints


def owned_probe_host(directory: Path, endpoint: tuple[str, str, int]) -> str | None:
    import ipaddress

    _scheme, host, port = endpoint
    addresses = sorted(address for address, bound_port in listening_endpoints(directory) if bound_port == port)
    for address in addresses:
        bound = ipaddress.ip_address(address)
        if host == "localhost":
            if bound.is_unspecified:
                return "127.0.0.1" if bound.version == 4 else "::1"
            if bound.is_loopback:
                return address
        else:
            requested = ipaddress.ip_address(host)
            if bound == requested:
                return host
            if bound.is_unspecified and bound.version == requested.version:
                return "127.0.0.1" if bound.version == 4 else "::1"
    return None


def restart_endpoint(url: str) -> tuple[str, str, int]:
    import ipaddress
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                or parsed.port is None or parsed.port < 1):
            raise ValueError("invalid URL")
        if parsed.hostname != "localhost":
            ipaddress.ip_address(parsed.hostname)
        return parsed.scheme, parsed.hostname, parsed.port
    except ValueError as error:
        raise LocalhostError("Restart requires the server's HTTP or HTTPS URL") from error


def wait_for_restart_ready(
    server: RestartedServer, endpoint: tuple[str, str, int],
    timeout: float = RESTART_READY_TIMEOUT, *, probe_target: str = "/",
) -> None:
    import http.client
    import ssl

    restarted = server.process
    scheme, host, port = endpoint
    deadline = time.monotonic() + timeout
    ready_since = None
    target = probe_target
    while time.monotonic() < deadline:
        if restarted.poll() is not None:
            if server.collector is not None:
                try:
                    server.collector.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            raise LocalhostError(f"The replacement exited with status {restarted.returncode}", log_path=server.log_path)
        ready = False
        if owned_probe_host(proc_directory(restarted.pid), endpoint):
            connection = (
                http.client.HTTPSConnection(host, port, timeout=0.3, context=ssl._create_unverified_context())
                if scheme == "https" else http.client.HTTPConnection(host, port, timeout=0.3)
            )
            try:
                connection.request(PROBE_METHODS[target], target, headers={"User-Agent": "omarchy-localhost"})
                ready = 100 <= connection.getresponse().status <= 599
            except (OSError, http.client.HTTPException):
                target = "/" if target != "/" else probe_target
            finally:
                connection.close()
        if ready and restarted.poll() is None:
            if ready_since is None:
                ready_since = time.monotonic()
            elif time.monotonic() - ready_since >= 0.2:
                return
        else:
            ready_since = None
        time.sleep(0.05)
    raise LocalhostError(f"The replacement did not become HTTP-ready within {timeout:g}s", log_path=server.log_path)


def prune_restart_logs(state_root: Path) -> None:
    try:
        logs = sorted(state_root.glob("restart-*.log"))
    except OSError:
        return
    for stale in logs[:-MAX_RESTART_LOGS]:
        try:
            stale.unlink()
        except OSError:
            pass


def write_bounded_log(log_fd: int, data: bytes, limit: int = MAX_RESTART_LOG_BYTES) -> None:
    if limit <= 0:
        raise ValueError("The log limit must be positive")
    if os.fstat(log_fd).st_nlink == 0:
        os.ftruncate(log_fd, 0)
        return
    size = os.lseek(log_fd, 0, os.SEEK_END)
    if len(data) >= limit:
        data = data[-limit:]
        os.lseek(log_fd, 0, os.SEEK_SET)
    elif size + len(data) > limit:
        keep = min(limit // 2, limit - len(data))
        os.lseek(log_fd, size - keep, os.SEEK_SET)
        tail = os.read(log_fd, keep)
        os.lseek(log_fd, 0, os.SEEK_SET)
        data = tail + data
    offset = 0
    while offset < len(data):
        offset += os.write(log_fd, data[offset:])
    os.ftruncate(log_fd, os.lseek(log_fd, 0, os.SEEK_CUR))


def relay_restart_log(input_fd: int, log_fd: int, ready_fd: int) -> None:
    """Drain output for the lifetime of a restarted server, then exit on EOF."""
    os.lseek(log_fd, 0, os.SEEK_END)
    os.write(log_fd, b"")
    os.write(ready_fd, b"1")
    os.close(ready_fd)
    try:
        while data := os.read(input_fd, 65536):
            try:
                write_bounded_log(log_fd, data)
            except OSError:
                # A full/unavailable filesystem must not block or SIGPIPE the server.
                continue
    finally:
        os.close(input_fd)
        os.close(log_fd)


def start_log_relay(log_fd: int) -> tuple[subprocess.Popen[bytes], int]:
    descriptors = []
    relay = None
    output_fd = None
    prepared = False
    try:
        input_fd, output_fd = os.pipe()
        descriptors.extend([input_fd, output_fd])
        ready_read, ready_write = os.pipe()
        descriptors.extend([ready_read, ready_write])
        relay = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "log-relay", "--input-fd", str(input_fd),
             "--log-fd", str(log_fd), "--ready-fd", str(ready_write)],
            pass_fds=(input_fd, log_fd, ready_write), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, close_fds=True,
        )
        os.close(ready_write)
        descriptors.remove(ready_write)
        readable, _, _ = select.select([ready_read], [], [], 2.0)
        if not readable or os.read(ready_read, 1) != b"1" or relay.poll() is not None:
            raise LocalhostError("Could not prepare the bounded restart log collector")
        prepared = True
        return relay, output_fd
    except (OSError, ValueError) as error:
        raise LocalhostError(f"Could not prepare the bounded restart log collector: {error}") from error
    finally:
        for descriptor in descriptors:
            if not prepared or descriptor != output_fd:
                os.close(descriptor)
        if not prepared and relay is not None:
            if relay.poll() is None:
                relay.terminate()
            try:
                relay.wait(timeout=3)
            except subprocess.TimeoutExpired:
                relay.kill()
                relay.wait(timeout=3)


def restart_process(
    pid: int, expected_start_time: int, url: str, probe_target: str = "/"
) -> RestartedServer:
    endpoint = restart_endpoint(url)
    if probe_target not in PROBE_METHODS:
        raise LocalhostError("Unknown restart probe target")
    with verified_process_handle(pid, expected_start_time) as (handle, directory):
        context = read_restart_context(directory)
        argv, environment, cwd, _executable = context
        probe_host = owned_probe_host(directory, endpoint)
        if not probe_host:
            raise LocalhostError("The original process no longer owns the server's listening port")
        endpoint = endpoint[0], probe_host, endpoint[2]
        state_root = Path(
            os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local" / "state"))
        ) / "omarchy" / "localhost"
        log_path = state_root / f"restart-{time.time_ns()}.log"
        try:
            state_root.mkdir(parents=True, exist_ok=True)
            log_file = os.fdopen(os.open(log_path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600), "r+b", buffering=0)
        except OSError as error:
            raise LocalhostError(f"Could not prepare the restart log: {error}") from error
        with log_file:
            relay, output_fd = start_log_relay(log_file.fileno())
            restarted = None
            try:
                verified_process_directory(pid, expected_start_time)
                if read_restart_context(directory) != context:
                    raise LocalhostError("The server launch context changed; refresh and try again")
                if not owned_probe_host(directory, endpoint):
                    raise LocalhostError("The original process no longer owns the server's listening port")
                if relay.poll() is not None:
                    raise LocalhostError("The restart log collector exited before launch")
                stop_process_handle(handle, pid)
                restarted = subprocess.Popen(
                    argv,
                    cwd=cwd,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=output_fd,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    close_fds=True,
                )
            except (OSError, ValueError) as error:
                message = f"Could not restart the server: {error}"
                try:
                    write_bounded_log(log_file.fileno(), (message + "\n").encode(errors="replace"))
                except OSError:
                    pass
                raise LocalhostError(message, log_path=log_path) from error
            finally:
                os.close(output_fd)
                if restarted is None:
                    try:
                        relay.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        relay.kill()
                        relay.wait(timeout=3)
    prune_restart_logs(state_root)
    server = RestartedServer(restarted, log_path, relay)
    wait_for_restart_ready(server, endpoint, probe_target=probe_target)
    return server


def run_command(
    command: Sequence[str], timeout: float,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            list(command),
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        raise LocalhostError(str(error)) from error


def bounded_docker_output(command: Sequence[str], timeout: float) -> tuple[int, bytes, bytes, bool]:
    return bounded_output(["docker", *command], timeout)


def bounded_output(command: Sequence[str], timeout: float) -> tuple[int, bytes, bytes, bool]:
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    output = bytearray()
    diagnostic = bytearray()
    deadline = time.monotonic() + timeout
    with process:
        streams = [process.stdout, process.stderr]
        try:
            while streams:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                readable, _, _ = select.select(streams, [], [], remaining)
                for stream in readable:
                    chunk = os.read(stream.fileno(), 16384)
                    if not chunk:
                        streams.remove(stream)
                    elif stream is process.stderr:
                        diagnostic.extend(chunk[:4096 - len(diagnostic)])
                    else:
                        available = MAX_DOCKER_INVENTORY_BYTES - len(output)
                        output.extend(chunk[:available])
                        if len(chunk) > available:
                            return 0, bytes(output), bytes(diagnostic), True
            status = process.wait(timeout=max(0, deadline - time.monotonic()))
        finally:
            if process.returncode is None:
                os.killpg(process.pid, signal.SIGKILL)
    return status, bytes(output), bytes(diagnostic), False


def discover_docker() -> int:
    """Forward complete inventory rows and keep both Docker streams bounded."""
    try:
        status, inventory, diagnostic, truncated = bounded_docker_output(
            ["ps", "--all", "--format", DOCKER_INVENTORY_FORMAT], 3,
        )
    except FileNotFoundError:
        return 127  # Docker is optional.
    except (TimeoutError, subprocess.TimeoutExpired):
        print("Docker discovery timed out", file=sys.stderr)
        return 1
    except OSError as error:
        print(error, file=sys.stderr)
        return 1

    if status:
        sys.stderr.buffer.write(diagnostic)
        return 1
    if truncated:
        inventory = inventory[:inventory.rfind(b"\n") + 1]
        print("Docker discovery is incomplete: container inventory exceeds 256 KiB", file=sys.stderr)
    sys.stdout.buffer.write(inventory)
    return 0


def discover_sites(container_ids: Sequence[str]) -> dict[str, dict[int, list[str | dict]]]:
    ids = list(dict.fromkeys(value for value in container_ids if CONTAINER_ID_RE.fullmatch(value)))[:128]
    if not ids:
        return {}
    import proxy_sites

    deadline = time.monotonic() + 3
    inventory: dict[tuple[str, ...], str] = {}

    def run(argv: Sequence[str], *, binary: bool = False) -> str | bytes:
        # All matching proxies can use the same successful Docker snapshot.
        # Keep config dumps and failures independent.
        key = tuple(argv) if not binary and argv[0] == "docker" and argv[1] in ("ps", "inspect") else None
        if key in inventory:
            return inventory[key]
        timeout = min(1.5, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError
        status, data, _, truncated = bounded_output(argv, timeout)
        if status or truncated:
            raise OSError("Proxy inventory unavailable")
        if binary:
            return data
        output = data.decode(errors="replace")
        if key is not None:
            inventory[key] = output
        return output

    results = {}
    try:
        status, output, _, truncated = bounded_docker_output([
            "inspect", "--type", "container", "--format", "[{{json .Id}},{{json .Path}},{{json .Args}},{{json .Name}},{{json .NetworkSettings.Ports}}]", *ids,
        ], 1)
        if (status and not output) or truncated:
            return {}
        for line in output.splitlines():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                full_id, entrypoint, args, name, ports = json.loads(line)
                if not CONTAINER_ID_RE.fullmatch(full_id):
                    continue
                container_id = next((value for value in ids if full_id.startswith(value)), None)
                if not container_id:
                    continue
                command = [entrypoint, *(args or [])]
                results[container_id] = proxy_sites.extract(full_id, command, name, ports or {}, run)
            except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.TimeoutExpired, RecursionError):
                continue
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return results


def docker_action(container_id: str, action: str) -> None:
    if not CONTAINER_ID_RE.fullmatch(container_id):
        raise LocalhostError("Invalid Docker container ID")
    listed = run_command(["docker", "ps", "-q", "--no-trunc"], timeout=3.0)
    if listed.returncode != 0:
        raise LocalhostError(listed.stderr.strip() or "Could not query Docker")
    running = {line.strip() for line in listed.stdout.splitlines() if line.strip()}
    matches = [value for value in running if value == container_id or value.startswith(container_id)]
    if len(matches) != 1:
        raise LocalhostError("The Docker container is no longer running")

    timeout = 15.0 if action == "stop" else 12.0
    command = ["docker", action]
    if action == "stop":
        command.extend(["--time", "10"])
    command.append(matches[0])
    completed = run_command(command, timeout=timeout)
    if completed.returncode != 0:
        raise LocalhostError(completed.stderr.strip() or f"Docker could not {action} the container")


def comma_separated_pids(value: str) -> list[int]:
    result = []
    for token in value.split(","):
        token = token.strip()
        if token.isdigit() and int(token) > 0:
            result.append(int(token))
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Secure Localhost plugin actions")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("discover-docker", help="List containers with bounded output")
    sites_parser = subparsers.add_parser("discover-sites", help="Find local hostnames from running proxy containers")
    sites_parser.add_argument("--containers", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="Read owned process metadata")
    inspect_parser.add_argument("--pids", required=True)
    inspect_parser.add_argument("--uid", required=True, type=int)
    inspect_parser.add_argument("--paths", default="[]", help="JSON array of Compose working directories")

    resource_parser = subparsers.add_parser("resources", help="Sample RAM independently of discovery")
    resource_parser.add_argument("--pids", required=True)
    resource_parser.add_argument("--uid", required=True, type=int)
    resource_parser.add_argument("--containers", default="")
    resource_parser.add_argument("--no-system", action="store_true")

    action_parser = subparsers.add_parser("process-action", help="Stop or restart a process")
    action_parser.add_argument("--action", choices=["stop", "force-stop", "restart"], required=True)
    action_parser.add_argument("--pid", required=True, type=int)
    action_parser.add_argument("--start-time", required=True, type=int)
    action_parser.add_argument("--url", default="", help="Original server URL for restart readiness")
    action_parser.add_argument("--probe-target", choices=PROBE_METHODS, default="/")

    docker_parser = subparsers.add_parser("docker-action", help="Stop or restart a container")
    docker_parser.add_argument("--action", choices=["stop", "restart"], required=True)
    docker_parser.add_argument("--id", required=True)

    relay_parser = subparsers.add_parser("log-relay", help="Collect bounded output from a restarted server")
    relay_parser.add_argument("--input-fd", required=True, type=int)
    relay_parser.add_argument("--log-fd", required=True, type=int)
    relay_parser.add_argument("--ready-fd", required=True, type=int)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    try:
        if arguments.command == "discover-docker":
            return discover_docker()
        if arguments.command == "discover-sites":
            json_print(discover_sites(arguments.containers.split(",")))
        elif arguments.command == "inspect":
            from project_metadata import ProjectInspector

            inspector = ProjectInspector()
            try:
                paths = json.loads(arguments.paths)
            except ValueError as error:
                raise LocalhostError("Invalid project paths") from error
            if not isinstance(paths, list) or len(paths) > 256 or not all(isinstance(path, str) for path in paths):
                raise LocalhostError("Invalid project paths")
            processes = inspect_processes(
                comma_separated_pids(arguments.pids), arguments.uid, inspector=inspector,
            )
            json_print({"ok": True, "processes": processes,
                        "projects": {path: inspector.inspect(path) for path in dict.fromkeys(paths)}})
        elif arguments.command == "resources":
            json_print({"ok": True,
                        "processes": sample_process_resources(comma_separated_pids(arguments.pids), arguments.uid),
                        "containers": inspect_container_memory(arguments.containers.split(",")),
                        "systemMemory": {} if arguments.no_system else read_system_memory()})
        elif arguments.command == "process-action":
            if arguments.action == "restart":
                server = restart_process(arguments.pid, arguments.start_time, arguments.url, arguments.probe_target)
                json_print({
                    "ok": True,
                    "message": "Server restarted",
                    "pid": server.process.pid,
                    "log": str(server.log_path),
                })
            else:
                signal_process(
                    arguments.pid,
                    arguments.start_time,
                    force=arguments.action == "force-stop",
                )
                json_print({
                    "ok": True,
                    "message": "Server force stopped" if arguments.action == "force-stop" else "Server stopped",
                })
        elif arguments.command == "docker-action":
            docker_action(arguments.id, arguments.action)
            json_print({
                "ok": True,
                "message": "Docker container stopped"
                if arguments.action == "stop"
                else "Docker container restarted",
            })
        elif arguments.command == "log-relay":
            relay_restart_log(arguments.input_fd, arguments.log_fd, arguments.ready_fd)
        return 0
    except LocalhostError as error:
        payload = {"ok": False, "error": str(error), "forceStopAvailable": error.force_stop_available}
        if error.log_path is not None:
            payload["log"] = str(error.log_path.absolute())
        json_print(payload)
        return 1


if __name__ == "__main__":
    sys.exit(main())

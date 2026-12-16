"""Read cumulative Linux CPU ticks, resident memory and Docker usage."""

import os
from pathlib import Path
import re
import subprocess
import time
from typing import NamedTuple, Sequence

CONTAINER_ID_RE = re.compile(r"^[0-9a-f]{12,64}$")


def proc_directory(pid: int) -> Path:
    return Path("/proc") / str(pid)


class ProcessStat(NamedTuple):
    start_time: int
    cpu_ticks: int


def read_process_stat(pid: int) -> ProcessStat:
    """Read identity and cumulative process CPU time from /proc/<pid>/stat."""

    try:
        raw = (proc_directory(pid) / "stat").read_text(errors="replace")
    except OSError as error:
        raise ProcessLookupError(f"PID {pid} is no longer running") from error

    closing = raw.rfind(")")
    fields = raw[closing + 2 :].split() if closing >= 0 else []
    # Fields start at state (3). utime and stime are 14 and 15, starttime is 22.
    if len(fields) <= 19:
        raise ProcessLookupError(f"Could not verify PID {pid}")
    try:
        return ProcessStat(int(fields[19]), int(fields[11]) + int(fields[12]))
    except ValueError as error:
        raise ProcessLookupError(f"Could not verify PID {pid}") from error


def read_process_memory(directory: Path) -> int:
    try:
        for line in (directory / "status").read_text(errors="replace").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass

    return -1


def sample_process_resources(pids: Sequence[int], expected_uid: int) -> list[dict[str, int | float]]:
    ticks_per_second = os.sysconf("SC_CLK_TCK")
    samples = []
    for pid in dict.fromkeys(pids):
        directory = proc_directory(pid)
        try:
            if directory.stat().st_uid != expected_uid:
                continue
            stat = read_process_stat(pid)
            sampled_at = time.monotonic()
            memory = read_process_memory(directory)
            if directory.stat().st_uid != expected_uid or read_process_stat(pid).start_time != stat.start_time:
                continue
        except OSError:
            continue
        samples.append({
            "pid": pid, "uid": expected_uid, "startTime": stat.start_time, "memoryBytes": memory,
            "cpuSeconds": stat.cpu_ticks / ticks_per_second, "sampledAt": sampled_at,
        })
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


def read_system_cpu(stat_path: Path = Path("/proc/stat")) -> dict[str, int]:
    """Sample cumulative machine ticks and the number of online logical CPUs."""
    try:
        with stat_path.open() as stream:
            fields = stream.readline().split()
            if len(fields) < 9 or fields[0] != "cpu":
                return {}
            # guest and guest_nice are already included in user and nice.
            ticks = [int(value) for value in fields[1:9]]
            cores = 0
            for line in stream:
                if not re.match(r"^cpu[0-9]+\s", line):
                    break
                cores += 1
    except (OSError, ValueError):
        return {}
    if not cores or min(ticks) < 0:
        return {}
    return {"cores": cores, "totalTicks": sum(ticks), "idleTicks": ticks[3] + ticks[4]}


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


def parse_docker_cpu(value: str) -> float:
    match = re.fullmatch(r"([0-9]{1,8}(?:\.[0-9]+)?)%", value.strip())
    return float(match[1]) if match else -1


def container_index(ids: Sequence[str]) -> dict[str, str | None]:
    """Docker reports short IDs in stats and full IDs in inspect. Skip ambiguous prefixes."""
    index = {}
    for value in ids:
        prefix = value[:12]
        index[prefix] = value if prefix not in index else None
    return index


def inspect_container_resources(container_ids: Sequence[str]) -> dict[str, dict[str, int | float]]:
    ids = list(dict.fromkeys(value for value in container_ids if CONTAINER_ID_RE.fullmatch(value)))
    if not ids:
        return {}
    resources = {}
    for offset in range(0, len(ids), 128):
        batch = ids[offset : offset + 128]
        index = container_index(batch)
        try:
            result = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{.ID}}\t{{.MemUsage}}\t{{.CPUPerc}}", *batch],
                check=False, capture_output=True, text=True, timeout=3,
            )
        except (subprocess.TimeoutExpired, OSError):
            continue
        if result.returncode != 0:
            continue
        sampled_at = time.monotonic()
        for line in result.stdout.splitlines():
            fields = line.split("\t", 2)
            if len(fields) < 2 or not CONTAINER_ID_RE.fullmatch(fields[0]):
                continue
            reported = fields[0]
            container_id = index.get(reported[:12])
            if container_id and (container_id.startswith(reported) or reported.startswith(container_id)):
                resources[container_id] = {
                    "sampledAt": sampled_at,
                    "memoryBytes": parse_docker_memory(fields[1]),
                    "cpuPercent": parse_docker_cpu(fields[2]) if len(fields) == 3 else -1,
                }
    return resources

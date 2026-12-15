"""Measure offscreen Quickshell panel updates in ms per operation."""

import argparse
import json
from pathlib import Path
from statistics import median

from qml_runtime import QmlRuntime, REPO, RUNTIME_ERRORS, output_of, result_payload


def measure(plugin, size):
    with QmlRuntime() as runtime:
        runtime.add_omarchy_imports()
        runtime.add_import("Subject", plugin)
        runtime.env["BENCH_SERVERS"] = str(size)
        fixture = plugin / "tests/qml/benchmark.qml"
        source = (fixture if fixture.exists() else REPO / "tests/qml/benchmark.qml").read_text()
        result = runtime.run(source, timeout=60)
        output = output_of(result)
        if result.returncode or RUNTIME_ERRORS.search(output):
            raise RuntimeError(output)
        return result_payload(output, "PANEL_BENCH")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="directory with the earlier qml/ tree")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    plugins = {"current": REPO}
    if args.baseline:
        plugins["baseline"] = args.baseline.resolve()
    for size in (16, 96):
        samples = {name: [] for name in plugins}
        for iteration in range(args.runs):
            order = list(plugins)
            if iteration % 2:
                order.reverse()
            for name in order:
                samples[name].append(measure(plugins[name], size))
        for name, runs in samples.items():
            timings = {key: median(row[key] for row in runs) for key in runs[0]}
            hidden = timings.pop("hiddenUpdates")
            print(json.dumps(dict(servers=size, build=name, median_ms=timings,
                                  hidden_updates_per_ten=hidden, samples=runs)), flush=True)


if __name__ == "__main__":
    main()

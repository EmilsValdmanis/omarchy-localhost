#!/usr/bin/env python3
"""Run Qt Quick tests inside Quickshell with the installed, real Omarchy UI.

Quickshell statically links its QML plugins, so qmltestrunner cannot load them.
The staging directory provides qs imports without installing/enabling the plugin.
"""

import argparse
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import sys

from qml_runtime import OMARCHY_SHELL, QUICKSHELL, REPO, RUNTIME_ERRORS, QmlRuntime, output_of, result_payload


def encode_gif(frames, delays, destination):
    # GIF stores delays in hundredths of a second. Keep still frames just once.
    timeline = frames / "frames.txt"
    timeline.write_text("".join(
        f"file {index}.png\noption framerate 100\nduration {ms / 1000:.2f}\n"
        for index, ms in enumerate(delays)
    ))
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(timeline),
        "-filter_complex", "split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
        "-fps_mode", "passthrough", "-loop", "0", "-final_delay", str(delays[-1] // 10),
        str(frames / "preview.gif"),
    ], check=True)
    shutil.copyfile(frames / "preview.gif", destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wayland-smoke", action="store_true", help="also load both hidden entry points on the current Wayland display")
    parser.add_argument("--gif", "--previews", action="store_true", help="regenerate the README and marketplace GIF with FFmpeg")
    args = parser.parse_args()
    repo = REPO
    if not QUICKSHELL or not (OMARCHY_SHELL / "Ui").is_dir():
        sys.exit("UI tests require Quickshell and the Omarchy shell")
    artifacts = Path(os.environ.get("LOCALHOST_TEST_ARTIFACTS", "/tmp/localhost-test-artifacts"))
    artifacts.mkdir(parents=True, exist_ok=True)
    with QmlRuntime() as qml:
        stage = qml.root
        qml.add_omarchy_imports()
        shutil.copyfile(repo / "tests/qml/shell.qml", stage / "shell.qml")
        env = qml.env
        env["LOCALHOST_TEST_ARTIFACTS"] = str(artifacts.resolve())
        # Exercise Docker latency without connecting to the user's daemon.
        docker_stub = qml.bin / "docker"
        docker_stub.write_text("#!/usr/bin/env bash\nif [[ ${1:-} == ps ]]; then sleep 2.5; echo 'fixture slow Docker daemon' >&2; exit 1; fi\n")
        docker_stub.chmod(0o755)
        if args.gif:
            if not shutil.which("ffmpeg"):
                sys.exit("The animated preview requires FFmpeg")
            config_home = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
            theme = Path(os.environ.get("LOCALHOST_PREVIEW_THEME", str(config_home / "omarchy/themes/motion-blur"))).expanduser()
            wallpaper = Path(os.environ.get("LOCALHOST_PREVIEW_WALLPAPER", str(theme / "backgrounds/01-wedge.webp"))).expanduser()
            for source in (theme / "colors.toml", theme / "shell.toml", wallpaper):
                if not source.is_file():
                    sys.exit(f"Preview asset missing: {source}. Set LOCALHOST_PREVIEW_THEME or LOCALHOST_PREVIEW_WALLPAPER.")
            env["LOCALHOST_PREVIEW_COLORS"] = (theme / "colors.toml").read_text()
            env["LOCALHOST_PREVIEW_SHELL"] = (theme / "shell.toml").read_text()
            destination = Path(os.environ.get("LOCALHOST_PREVIEW_DIR", str(repo))).resolve()
            destination.mkdir(parents=True, exist_ok=True)
            env["LOCALHOST_PREVIEW_DIR"] = str(qml.runtime)
            env["LOCALHOST_PREVIEW_WALLPAPER"] = wallpaper.resolve().as_uri()
            shutil.copyfile(repo / "tests/qml/previews.qml", stage / "shell.qml")
            shutil.copyfile(repo / "tests/qml/Marketplace.qml", stage / "Marketplace.qml")
            shutil.copyfile(repo / "tests/qml/DemoPhone.qml", stage / "DemoPhone.qml")
            preview = qml.run(timeout=60)
            output = output_of(preview)
            print(output, end="")
            if preview.returncode or RUNTIME_ERRORS.search(output):
                sys.exit("Preview rendering failed")
            summary = result_payload(output, "LOCALHOST_PREVIEWS")
            if summary["failed"] or not summary["delays"]:
                sys.exit("Preview rendering failed")
            encode_gif(qml.runtime, summary["delays"], destination / "preview.gif")
            print(f"Updated {destination / 'preview.gif'}")
            return
        fixture = subprocess.Popen([sys.executable, str(repo / "tests/http_fixture.py")],
                                   stdout=subprocess.PIPE, text=True, cwd=repo)
        try:
            with selectors.DefaultSelector() as ready:
                ready.register(fixture.stdout, selectors.EVENT_READ)
                if not ready.select(timeout=5):
                    sys.exit("HTTP fixture did not start")
            try:
                ports = json.loads(fixture.stdout.readline())
            except ValueError:
                sys.exit("HTTP fixture could not bind to loopback")
            env.update(LOCALHOST_TEST_PORT=str(ports[0]), LOCALHOST_TEST_SECOND_PORT=str(ports[1]),
                       LOCALHOST_TEST_PID=str(fixture.pid), LOCALHOST_TEST_PROJECT_ROOT=str(repo))
            try:
                result = qml.run(timeout=90)
            except subprocess.TimeoutExpired as error:
                print(error.stdout or b"")
                sys.exit("UI tests timed out")
        finally:
            if fixture.poll() is None:
                fixture.terminate()
            fixture.wait(timeout=5)
            fixture.stdout.close()
        output = output_of(result)
        (artifacts / "qml.log").write_text(output)
        print(output, end="")
        summaries = re.findall(r"LOCALHOST_RESULT (\{[^\n]+\})", output)
        if result.returncode or len(summaries) != 1:
            sys.exit("Quickshell did not complete the UI tests")
        summary = json.loads(summaries[0])
        expected = len(re.findall(r"function test_\w+\(", (repo / "tests/qml/shell.qml").read_text()))
        if summary["failed"] or summary["skipped"] or summary["tests"] != expected:
            sys.exit("UI tests failed or did not all execute")
        if re.search(r"(?:TypeError|ReferenceError|Binding loop|Unable to assign|Required property)", output):
            sys.exit("QML runtime errors detected")
        print(f"Passed {summary['tests']} Quickshell UI tests. Artifacts: {artifacts}")
        if args.wayland_smoke:
            display = os.environ.get("WAYLAND_DISPLAY", "")
            if not display:
                sys.exit("--wayland-smoke requires WAYLAND_DISPLAY")
            if not os.path.isabs(display):
                display = str(Path(os.environ["XDG_RUNTIME_DIR"]) / display)
            shutil.copyfile(repo / "tests/qml/wayland.qml", stage / "shell.qml")
            # Omarchy also resolves its Hyprland socket through the real runtime.
            env.update(QT_QPA_PLATFORM="wayland", WAYLAND_DISPLAY=display,
                       XDG_RUNTIME_DIR=os.environ.get("XDG_RUNTIME_DIR", str(qml.runtime)))
            smoke = qml.run()
            output = output_of(smoke)
            (artifacts / "wayland.log").write_text(output)
            print(output, end="")
            if (smoke.returncode
                    or "LOCALHOST_WAYLAND_SMOKE emils.localhost false" not in output
                    or "LOCALHOST_BAR_LABEL PASS" not in output
                    or "LOCALHOST_PANEL_ROUTING PASS" not in output
                    or re.search(r"\b(?:WARN|ERROR)\b", output)):
                sys.exit("Wayland entry-point smoke test failed")
            print("Both plugin entry points and themed bar label passed on Wayland")


if __name__ == "__main__":
    main()

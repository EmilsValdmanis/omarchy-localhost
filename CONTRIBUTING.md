# Contributing

Thanks for helping improve Localhost.

## Before you start

- Search existing issues before opening a new one.
- Use an issue template for bugs and feature requests.
- Keep changes focused. For a substantial behavior or UI change, open an issue
  first so the approach can be agreed on before implementation.
- Report security vulnerabilities privately as described in
  [SECURITY.md](SECURITY.md).

## Development

Localhost targets the Quickshell-based Omarchy 4 / Quattro plugin API. Run the
available checks before opening a pull request:

```bash
./check
```

`./check` runs the JavaScript and Python tests, manifest validation, Qt 6 QML
lint, and native UI tests inside an isolated Quickshell instance. It also loads
both hidden entry points on Wayland when a local display is available. It does
not install the plugin or change your bar configuration.

The UI suite sends native wheel and keyboard events, checks scrolling after
model changes, verifies small popups and font scaling, tests QR pixels and
process cancellation, grouping and shared actions, and discovers/stops a
disposable process with two loopback HTTP listeners. It also verifies local/LAN
copy shortcuts, collapsible project and skip groups, CPU and RAM hover details,
stable colors, independent Docker latency, and resource sampling history.
The isolated runner stubs Docker so tests never connect to your daemon.
CLI tests cover target selection with a fake shell and run the executable
against an isolated Quickshell IPC socket with two widget instances. The latter
stubs browser and clipboard commands and checks the QR confirmation dialog
without authorizing any changes.
Model and helper tests
cover framework arguments, port selection, repository/workspace metadata, and
bounded restart logs after the action helper has exited.
Only that fixture's verified PID is stopped. Screenshots and logs go to
`/tmp/localhost-test-artifacts` (override with `LOCALHOST_TEST_ARTIFACTS`).

For systems without Omarchy, run the portable checks:

```bash
node --test --test-isolation=none tests/*.mjs
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

CI runs those checks plus native QML lint and runtime tests on the October 1,
2026 Arch Linux snapshot with Qt 6.11, Quickshell, and Omarchy v4.0.2's actual
shared components. The snapshot keeps Qt and Quickshell compatible with that
shell release; Qt 6.12's built-in `Color` singleton shadows its theme singleton.
Update the snapshot and shell reference together when upgrading the UI runtime.
The native tests require
Qt 6, `ss`, `curl`, Python 3.11+ and `qrencode`; no desktop session is needed. Set
`OMARCHY_PATH` to test another Omarchy checkout. `tests/lint_qml.py` explicitly
uses Qt 6 (`QMLLINT` can override its path), allows only documented upstream
metadata gaps, and rejects other warnings. Wayland entry-point loading requires
a local compositor and is covered by `./check` on Omarchy.

## Panel performance

Run `python3 tests/benchmark_panel.py` to time the panel in offscreen
Quickshell with 16 and 96 simulated servers. The larger fixture includes
eight proxies with three sites each. To compare with an earlier copy of
the plugin, pass `--baseline /path/to/older/plugin --runs 7`. The directory
must contain the earlier `qml/` tree. Include that version’s
`tests/qml/benchmark.qml` when comparing across changes to the panel’s
input format. The runner uses each version’s fixture when available.

The benchmark alternates build order, warms each operation, and reports
the median of the per-run averages in milliseconds. It measures synchronous
search, folding, selection and RAM updates. It also counts memory summary
changes during ten samples with the panel closed. Rendering and discovery
are outside these measurements.

## Animated preview

Regenerate the shared marketplace and README preview after UI changes.

```bash
python3 tests/run_qml.py --gif
```

The command uses FFmpeg to encode `preview.gif`, a 2160×720 loop of branch
search, keyboard selection and QR sharing. The existing `--previews` flag
also generates this GIF. Marketplace cards can crop the sides down to about
2:1. Keep the text, panel and phone in the center and check the first frame
as a still. The renderer checks each frame against that crop and limits the
animation to 120 megapixels total.

The preview uses the actual panel, fixed demo data, the installed
[Motion Blur](https://github.com/erikrjohansson/omarchy-motion-blur-theme)
palette and wedge-car wallpaper by Erik Johansson, iA Writer Quattro, and JetBrains
Mono. The theme is read from `~/.config/omarchy/themes/motion-blur` (respecting
`XDG_CONFIG_HOME`); its original wallpaper is not duplicated in this repository.
Keep the preview credit and [third-party notices](THIRD_PARTY_NOTICES.md) with the image.

Set `LOCALHOST_PREVIEW_THEME` to another theme directory,
`LOCALHOST_PREVIEW_WALLPAPER` to an image path, or `LOCALHOST_PREVIEW_DIR` to
save elsewhere. The preview QR retains the Rick Astley easter egg. Rendering
uses an isolated Quickshell instance and leaves the desktop theme unchanged.
Inspect the GIF before committing. The fixtures and keyboard sequence
live in `tests/qml/previews.qml`, the animated layout in `tests/qml/Marketplace.qml`,
and the illustrated mobile checkout in `tests/qml/DemoPhone.qml`.

## Pull requests

1. Create a branch from `main`, or from the preceding PR's branch for a stack.
2. Add tests for behavior changes where practical.
3. Update documentation when user-facing behavior changes.
4. Open a pull request and complete the checklist.
5. Resolve review conversations and wait for required checks to pass.

For a native GitHub stack, target each dependent PR at the preceding PR's
branch, then register the chain using GitHub's **Create stack** option,
`gh stack`, or the stacks REST API. Matching base branches alone does not
register a native stack. Link both layers in their descriptions and verify
that GitHub shows the stack map. Review from bottom to top. Merging the top
PR can merge the entire stack; merging only a lower layer automatically
rebases and retargets the remaining layers. GitHub supports merge, squash,
and rebase methods for native stacks.

## Releases

To ship a stable version, bump `manifest.json` using `major.minor.patch`.
After the PR merges and both CI jobs pass on `main`, the workflow runs
`gh release create --generate-notes`. The release title is just the version,
such as `v0.9.0`. GitHub generates "What's Changed", PR links, contributor
credits, and a full changelog comparison from the merged pull requests.

No manual changelog or release notes are required. Already published versions
are skipped. The release targets the tested commit, and publishing is skipped
if `main` has advanced. Rerun CI after a transient publication failure.

Marketplace verification is a separate step after release: submit the full
merged commit SHA through the [verification form](https://github.com/omacom/omarchy-plugin-marketplace/issues/new?template=verify-plugin.yml),
selecting “Verify and publish a newer upstream commit”. Verification covers
that exact commit and requires the marketplace's checks and maintainer approval.

By contributing, you agree that your contribution is licensed under the MIT
License used by this repository.

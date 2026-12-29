# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).
Releases before 1.0.0 (`0.x`) could include breaking changes in minor bumps.

**Versioning convention:** bump `version` in `pyproject.toml`, move the
`[Unreleased]` entries below into a new `## [x.y.z] - YYYY-MM-DD` section,
commit, then tag the commit `vx.y.z` and push the tag — that triggers the
PyPI publish workflow.

## [Unreleased]

### Changed
- Auto-refresh now runs about every 2 s during a steady stream of Docker events,
  where it used to wait for them to stop.
- Container search matches the name, image, state and health, but no longer the
  status text, so exit codes can't be searched.
- The log view keeps the newest 20,000 rows.
- Textual 8.2.6 or newer is now required.
- `docker` commands now time out: 30 minutes for copy and Compose up, 10 minutes
  for other Compose actions, 60 s for Compose config and 10 s for the exec shell
  check.

### Fixed
- Stopped containers show their age again, and uptime sort orders them.
- Images from a registry with a port are split into repository and tag
  correctly.
- Deleting a single item no longer freezes the app, and a second delete is
  refused while one is running.
- The side log panel no longer gets stuck on "following" with nothing in it.
- The log view no longer grows without limit, and `n`/`N`, the match count and
  mouse selection stay correct as old lines are trimmed or wrapped.
- A slow Docker call no longer shows the daemon as disconnected.
- Compose and `docker cp` can no longer hang waiting for input, and output that
  isn't valid UTF-8 no longer ends a rebuild.
- A failed volume size or disk usage request shows a message instead of wiping
  the sizes or showing zeros.
- The rebuild progress screen is styled like the pull screen.
- Faster footer and Prune totals when many items are marked.
- The log file is written as UTF-8, and repeated connection failures no longer
  fill it with tracebacks.

## [1.0.0] - 2026-12-11

DockSurf's look and feel is rebuilt ("Tide"). A side column now follows your
selection, Prune is a full screen, and every tab has groups, filters and its own
live panels.

### Upgrade notes
- `l` now opens the full-view logs and `z` hides the side column. `z` used to
  expand the log pane. `Esc` backs out one level at a time.
- The Containers columns are now Name, State, Uptime, Ports, Image. The per-row
  CPU/MEM columns are gone; the live panel shows them for the focused container.
- Only three themes remain. If your saved theme was one of the old ones, you
  land on the new default, Tide.
- Prune is a full screen (`P`) instead of the old five-button dialog.

### Added
- **A side column that follows your selection.** Move down the list and the detail
  card, live CPU/memory/network/block-I/O sparklines and the focused container's
  logs update on their own (`[ui] side_logs`, on by default). Each tab adds its
  own panels: image layers, a volume's "safe to delete" and disk-usage panels,
  and a network's topology and endpoints.
- **Groups and filters.** Volumes group into In Use / Orphaned, and networks
  into Compose projects / Other / Built-in. `F` cycles status chips: running /
  stopped / failed for containers, in use / unused / dangling for images. New
  columns cover container ports and state, image status and a shortened
  registry name, volume project and size, and network subnet and container count.
- **Jump to related.** Press `enter` on an image, volume or network to go to the
  container(s) using it.
- **Fits small terminals.** Below 120×30 a compact layout takes over, and `z`
  shows the side panels as an overlay.
- **Full-screen Prune (`P`).** See disk usage, pick from six targets (stopped
  containers, dangling images, unused images, unused networks, orphaned volumes,
  build cache), preview exactly what would go, and narrow by age (all / 7d / 30d).
- **A clearer help screen (`?`).** The active tab's keys come first, `/` filters,
  and destructive keys are in red.
- **Three themes** — Tide (the new default), Forest and Abyss — cycled with `M`
  and remembered across runs.
- A whale, on `~`.

### Changed
- Confirmation boxes (delete, Compose down, rebuild, prune): `y` confirms, `n`
  or `Esc` cancels, and **No** is focused when the box opens, so `Enter` never
  confirms by accident. Buttons show their key (`Delete [y]`, `No [n]`), and the
  Force checkbox now says what it does.

### Removed
- The old themes (`nightcity`, `linen`, `sakura`, `ansi-dark`, `ansi-light`).
- The old header, footer and status bar, replaced by the new top and bottom bars.

### Fixed
- Container status, including health (starting → healthy/unhealthy), now updates
  on its own, with no need to press `r`.
- DockSurf reopens on the tab you left, with its table focused, instead of
  always starting on Containers.
- The space freed by deleting marked images is no longer overstated. It counts
  only what Docker would actually reclaim, leaving out layers shared with images
  you keep, and says "frees at least" when several images are marked. It shows
  `computing…` for a few seconds on a large daemon while Docker works it out.

## [0.3.1] - 2026-07-23

### Added
- Rebuild a Compose service in place (`B`): rebuilds the service's image from
  source and recreates just its container (`docker compose up -d --build
  --no-deps`). Streams the build in a modal and, on success, opens
  the recreated container's logs. Image-only services (no `build:` section) are
  detected and skipped; the confirmation is skippable via `confirm.rebuild`.
- Log pane: mouse drag-to-select now works — drag over log text to highlight it,
  then `Ctrl+C` to copy. Textual's `RichLog` has no selection support (it never
  maps click coordinates or paints the highlight), so DockSurf ships a
  `SelectableRichLog` that implements selection over the rendered lines.

### Changed
- Containers tab: dropped the Status column (it scrolled off-screen on
  narrower terminals and duplicated what the detail pane already shows) in
  favour of a colored dot before each container's name — and each Compose
  project's name — so state is visible at a glance without scrolling.
  Sorting by Status is no longer available now that there's no column header
  to click; sort by Name or Image instead.

### Fixed
- Log pane: container log lines containing raw ANSI escape codes (some apps
  colour their own stdout unconditionally, even without a TTY) leaked the raw
  codes into copied/exported text and threw off `RichLog`'s cell-width
  bookkeeping, letting content bleed into the scrollbar gutter. Now stripped
  at ingestion.
- Whale (`~`): the tail-fin and lobe frames were missing a trailing space,
  misaligning the ASCII art by one column as it cycled.

## [0.2.1] - 2026-07-15

### Fixed
- README's screenshot and doc links (Quickstart/Keybindings/Changelog) used
  paths relative to the repo, which only resolve on GitHub — PyPI renders the
  README standalone with no bundled files, so the image showed as broken and
  the doc links 404'd. Switched to absolute `github.com`/`raw.githubusercontent.com`
  URLs, which work identically on both.

## [0.2.0] - 2026-07-15

### Added
- PyPI install/release info
- Add Container tab image in README
- Include tab jump keys in docs

## [0.1.0] - 2026-07-15

### Added
- Compose-aware container grouping, with project-wide up/down/stop/start/restart
  and interleaved, colour-coded per-service logs.
- Live resource stats (CPU %, memory, network, block I/O) streamed into the
  detail pane for the selected running container.
- Full-control log viewer: live follow, in-log search, timestamps toggle,
  configurable tail depth / `--since` window, line wrap, and buffer export.
- Multi-select and bulk actions across containers, images, volumes, and networks.
- Inspect (raw `docker inspect` JSON, searchable) and prune (containers,
  dangling images, unused volumes/networks, or everything at once).
- Image, volume, and network management: pull with live progress, layer
  history, tagging, dangling-image bulk cleanup, per-volume disk size,
  network create/connect/disconnect.
- Power-user exec (custom command/user) and `docker cp` in/out of a container.
- `docker system df` disk usage breakdown on demand.
- In-app Docker context switching and auto-reconnect on daemon restart.
- Curated themes with cycling (`M`), and a network topology visualization.

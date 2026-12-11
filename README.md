# docksurf

A keyboard-driven terminal UI for visualising and managing Docker resources like containers, images, volumes, and networks. Compose-aware and live: it reacts to Docker events on its own and streams real time resource usage, so you're observing, not polling. No GUI, no browser tab.

![docksurf's container tab](https://raw.githubusercontent.com/praneeth-etta/docksurf/main/docksurf-container-tab.png)

*The Containers tab: Compose projects as a collapsible tree, a detail card, live stats and logs for the focused container.*

**Docs:** [Quickstart](https://github.com/praneeth-etta/docksurf/blob/main/QUICKSTART.md) · [Full keybindings reference](https://github.com/praneeth-etta/docksurf/blob/main/KEYBINDINGS.md) · [Changelog](https://github.com/praneeth-etta/docksurf/blob/main/CHANGELOG.md)

## Highlights

- **Live by default** — the tables auto-refresh on `docker events` (container start/stop/die, image pull/delete, …); `r` is a manual reload.
- **Local or remote** — honours your active `docker context` on startup: local, Docker Desktop, Colima, or a remote host over SSH/TCP.
- **Docker Compose aware** — containers grouped by project into a collapsible tree, with project-wide up/down/stop/start/restart, colour-coded per-service logs, and `B` to rebuild + recreate a single service in place.
- **A side column that follows your cursor** — move down the list and the detail card, live stats and logs for the focused row update on their own. Every tab has its own panels: image layers, an orphaned volume's "safe to delete" card, a network's topology and endpoints.
- **Live resource stats** — CPU %, memory, network and block I/O streamed as sparklines for the focused running container.
- **Status chips and groups** — `F` filters containers by running / stopped / failed and images by in use / unused / dangling; volumes group into IN USE / ORPHANED and networks into Compose projects / other / built-in.
- **Jump to related** — `enter` on an image, volume or network takes you to the container(s) using it.
- **Fits any terminal** — a wide two-pane layout, and a compact layout under 120×30 with the side panels one `z` away. Three themes (Tide, Forest, Abyss), cycled with `M` and remembered.
- **Full lifecycle control** — pause/unpause and kill sit alongside stop/start/restart, so a `stop` that hangs on its 10s timeout never needs the CLI.
- **Multi-select + bulk actions** — mark rows on any tab and stop/start/remove them as a batch; ideal for cleaning up after a test run.
- **Inspect & prune** — the full raw `docker inspect` JSON for any resource in a searchable modal, plus a full-screen prune (`P`): disk usage, six targets (stopped containers, dangling images, unused images, unused networks, orphaned volumes, build cache), a per-item preview of exactly what would go, and an age filter (all / 7d / 30d).
- **Full image/volume/network CRUD** — pull, tag, and layer-history for images; create + size-on-disk for volumes; create + connect/disconnect for networks (see [Tabs](#tabs)).
- **Power-user exec & copy** — a custom exec command with a chosen user, `docker cp` in/out of a container, and an on-demand `docker top` process snapshot, all via quick prompts.
- **Full control log viewer** — logs stream in the side panel for the focused container (or merged and colour-coded for a whole Compose project); `l` opens them full-view with live follow, in-log search, timestamps, configurable tail/`--since`, and mouse drag-to-select text to copy (`Ctrl+C`).
- **Operational signals at a glance** — colour-coded health, uptime and restart count, plus recent health-check probe output in the detail card.
- **In-app context switching** — list and switch Docker contexts from inside the TUI (`D`), remembered across restarts.
- **Auto-reconnect** — if the daemon goes down mid-session, DockSurf reconnects and refreshes on its own the moment it's back.

## Requirements

- Python 3.11+ (not needed for the standalone binaries)
- A reachable Docker daemon (local, or a remote one via `docker context`)
- The `docker` CLI on `PATH` only needed for exec-shell (`e`/`E`), Compose project actions (`ctrl+u`/`ctrl+k`), and file copy (`C`); everything else uses the SDK. DockSurf degrades gracefully if it's absent.

## Install

```bash
pip install docksurf
docksurf
```

Or without installing: `uvx docksurf`. Standalone binaries (no Python required) are on the [latest release](https://github.com/praneeth-etta/docksurf/releases/latest). Releases are published by a tagged GitHub Actions workflow using PyPI Trusted Publishing (OIDC, no stored credentials).

Full install options (pip/uvx/binary/source) and a first run in under 2 minutes: see [QUICKSTART.md](https://github.com/praneeth-etta/docksurf/blob/main/QUICKSTART.md).

## Usage

Launch `docksurf` and you land on the Containers tab, cursor on the first row.

- **Move around** — `↑`/`↓` between rows, `Tab` to switch panels, `1`-`4` (or `[`/`]`) to jump tabs, `z` to hide the side column (or, in the compact layout, to show it).
- **Act on a container** — `s`/`S`/`x` to stop/start/restart, `p` to pause, `K` to kill, `e` to exec a shell in, `l` for full-view logs.
- **Find something** — `/` to search/filter the active tab, `F` to cycle its status chip, `enter` on an image/volume/network to jump to the container using it.
- **Do it in bulk** — `space` to mark rows across the tab, then `d` to stop/remove them together.
- **Dig deeper** — `i` for the raw `docker inspect` JSON, `Y` to copy a resource's details to the clipboard.
- **Everything else** — `?` opens the in-app help screen with every binding, scoped to whatever you're focused on.

| Key            | Action                                                    |
| -------------- | --------------------------------------------------------- |
| `?`            | Help screen with every keybinding, in-app                 |
| `r`            | Refresh all Docker data                                   |
| `/`            | Search / filter the active tab                            |
| `F`            | Cycle the status chip (Containers / Images)               |
| `↑`/`↓`, `Tab` | Navigate rows / switch panels                             |
| `1`-`4`        | Jump directly to Containers / Images / Volumes / Networks |
| `enter`        | Jump to the related container (Images / Volumes / Networks) |
| `z`            | Hide / show the side column                               |
| `s`/`S`/`x`    | Stop / start / restart (Containers tab)                   |
| `e`            | Exec shell into the focused container                     |
| `l`            | Full-view logs                                            |
| `space`        | Mark for a bulk action                                    |
| `d`            | Delete the selected (or marked) resource                  |
| `i`            | Inspect (raw `docker inspect` JSON)                       |
| `P`            | Prune screen                                              |
| `w`            | Disk usage (`docker system df`)                           |
| `D`            | Switch Docker context                                     |
| `M`            | Cycle theme                                               |
| `~`            | A whale                                                   |
| `q`            | Quit                                                      |

Full per-tab reference (logs keys, Compose header behaviour, everything else): [KEYBINDINGS.md](https://github.com/praneeth-etta/docksurf/blob/main/KEYBINDINGS.md).

## Tabs

The screen is a top bar (tab counts, what's up/down/failed, connection), the list on the left, a side column on the right, and a bottom bar whose hints change with the row under the cursor. Every tab supports `space` to mark rows for multi-select + bulk actions — see [Usage](#usage).

**Containers** — all containers (running and stopped), **grouped by Compose project** into a collapsible tree (with a rollup of how many are up), standalone containers below. Columns: name, state, uptime, ports, image; filter with the running / stopped / failed chips (`F`). The side column shows a detail card (identity, runtime, health with recent probe output, ports, networks, collapsible env vars and an on-demand `docker top` snapshot with `t`), live CPU/mem/net/block-IO sparklines, and the container's logs. For a Compose service, `B` rebuilds and recreates just that container, streamed live.

**Images** — all images with registry-shortened repository names, size, created date and a status of *In Use*, *Unused* or *Dangling* (also chips). A disk-usage line sits above the list. The card shows architecture and which containers use the image, with a layers panel under it. Pull new images with live progress (`+`), view per-layer history (`h`), retag (`y`), one-key mark-all-dangling for bulk cleanup (`a`), and `enter` to jump to a container that uses the image.

**Volumes** — grouped into *In Use* and *Orphaned*, with driver, owning Compose project, and a size column filled in on demand (`b`; sizing is slow, so it's never automatic). The card shows mountpoint, labels and attached containers; an orphaned volume also gets a "safe to delete" panel, and a disk-usage panel shows the daemon's totals. Create volumes with `+`.

**Networks** — grouped into *Compose projects*, *Other* and *Built-in* (which can't be deleted). Columns: name, driver, scope, subnet and container count. The card shows driver, scope, subnet and gateway; a topology diagram and an endpoints panel show each attached container's IP/MAC. Create networks (`+`) and connect/disconnect containers (`v`/`m`).

**Prune** (`P`, from any tab) — a full-screen view of what Docker could reclaim. The top panel is `docker system df` as bars (images, build cache, volumes, containers) with the reclaimable share highlighted. Pick targets with `space`/`a` (`S` ticks every safe one), each tagged with its risk (safe / re-pull needed / data loss); preview the exact items on the right, narrow by age with `A`, and `enter` to prune. A strip at the bottom shows what's selected and roughly how much it frees. Risky targets start unticked, and it opens on the volumes target when your cursor is on the Orphaned group.

![docksurf's prune screen](https://raw.githubusercontent.com/praneeth-etta/docksurf/main/docksurf-prune-screen.png)

*The Prune screen on the orphaned-volumes target: disk usage, the six targets with their risk, and a per-item preview. Anonymous volumes are pre-ticked; named ones (with their Compose project) stay unticked.*

## Configuration

DockSurf writes a commented starter `config.toml` on first run (`~/.config/docksurf/config.toml` on Linux; the OS config directory elsewhere). Every key is optional:

```toml
[logs]
default_tail = 500            # lines to load when opening logs; an integer or "all"
default_since_seconds = 0     # 0 = no --since window

[confirm]                     # ask before…
delete = true                 # removing a container/image/volume/network
compose_down = true           # docker compose down
rebuild = true                # rebuilding a Compose service
prune = true                  # any prune

[ui]
side_logs = true              # stream the focused container's logs in the side column
```

Use `docksurf --config PATH` to load a different file. The last tab, per-tab sort order and theme are remembered across runs.

## How it works

The code is split in two layers. `core/` owns Docker I/O and every decision — table filtering/sorting/grouping, delete and prune planning, what each card and bar says — and never imports Textual. `tui/` only paints what core returns and wires up threads and timers. Docker I/O goes through the [Docker SDK for Python](https://docker-py.readthedocs.io/), with three narrow subprocess exceptions where the SDK has no equivalent: interactive exec-shell (needs a real TTY), Compose project actions (docker-py has no Compose support), and `docker cp` (its directory/trailing-slash semantics aren't worth reproducing over raw tar archives). Resource lists are fetched in parallel and kept live via `docker events` (debounced, selection-preserving) rather than polling; stats and logs stream straight from the SDK, with a Compose project's logs merged and colour-coded per service.

DockSurf also honours whatever `docker context` you're on — matching the `docker` CLI's own precedence (`DOCKER_HOST` → active context → default socket) — so it works against a local daemon, Docker Desktop, Colima, or a remote host over SSH/TCP with no extra config. Switching contexts in-app (`D`) never touches `~/.docker/config.json` — DockSurf just opens its own connection elsewhere — and the choice is remembered across restarts. If the daemon goes down mid-session, DockSurf retries on its own and reconnects the moment it's back.

## Logging

App logs go to `~/.local/share/docksurf/docksurf.log`, never stdout (which belongs to the TUI), useful when debugging refresh errors, failed Docker API calls, or connection issues.

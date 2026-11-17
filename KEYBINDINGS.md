# Keybindings

Full keybinding reference for DockSurf. For the handful you'll use constantly, see the [main README](README.md#usage). Inside the app, `?` opens the same reference: the active tab's keys first, `/` to filter, destructive keys in red. The bottom bar always shows the keys that apply to the row under your cursor.

## Global

| Key     | Action                                                    |
|---------|------------------------------------------------------------|
| `r`     | Refresh all Docker data                                    |
| `/`     | Open search / filter for the active tab (`Enter` or `Esc` returns to the list; the query is kept) |
| `F`     | Cycle the status chip filter — containers: running / stopped / failed; images: in use / unused / dangling |
| `i`     | Inspect focused resource — full `docker inspect` JSON, searchable (works on any tab) |
| `Y`     | Copy the focused resource's details to the clipboard       |
| `P`     | Prune screen — see [Prune screen](#prune-screen) below     |
| `w`     | Disk-usage screen (`docker system df`)                     |
| `D`     | Switch Docker context — in-app only, never touches `docker context use` (see [How it works](README.md#how-it-works)) |
| `M`     | Cycle theme (Tide → Forest → Abyss); remembered across runs |
| `z`     | Hide / show the side column. Wide layout: the list takes the full width. Compact layout: shows the side panels over the list (`z` or `Esc` goes back) |
| `space` | Mark the focused row for a bulk action (or collapse/expand a group header — see below) |
| `escape`| Back out one level: leave full-view logs, else leave the compact side overlay, else clear all marks on the active tab |
| `?`     | Help screen                                                 |
| `ctrl+p`| Command palette                                             |
| `q`     | Quit                                                        |
| `d`     | Delete the selected resource — or every marked resource — with confirmation |
| `Tab`   | Switch between panels                                       |
| `↑/↓`   | Navigate rows                                               |
| `1`-`4` | Jump directly to the Containers / Images / Volumes / Networks tab |
| `[` / `]` | Previous / next tab                                       |
| `~`     | A whale. Just for fun                                       |

**Multi-select + bulk actions**: mark any number of rows with `space` (on any tab), then `s`/`S`/`d` act on the whole marked set instead of just the focused row — e.g. mark five stopped test containers and `d` once to remove them all behind a single confirmation. Bulk stop/start silently skips marked containers that don't qualify (already stopped/running); bulk delete reuses each resource's normal guards (in-use volumes, built-in networks aren't touched). The Images footer shows how much space the marked images would free (at least that much when several are marked).

**Groups**: Compose projects on the Containers tab, and the IN USE / ORPHANED groups on Volumes and COMPOSE PROJECTS / OTHER / BUILT-IN groups on Networks, can be collapsed with `space` on their header row.

## Layouts

DockSurf picks its layout from the terminal size. At 120×30 or larger it shows the list with a side column (detail card, live stats, logs, and each tab's own panels). Below that it switches to a compact layout: fewer columns, a shorter top and bottom bar, and the filter row hidden until you press `/`. In compact mode, `z` brings up the side panels full-size and `z`/`Esc` returns to the list.

## Containers tab

The container/project keys are context-sensitive: on a Compose **project header** (compose stack) row they act on the whole project; on a single container row they act on that container. When rows are marked, `s`/`S` act on the marked set instead (see above).

| Key | On a container row                              | On a project header row          |
|-----|--------------------------------------------------|-----------------------------------|
| `s` | Stop container                                    | Stop whole project               |
| `S` | Start container                                   | Start whole project              |
| `x` | Restart container                                 | Restart whole project            |
| `p` | Pause / unpause container                         | —                                 |
| `K` | Kill container (`SIGKILL`) — no confirmation, the escape hatch when `stop` hangs | — |
| `l` | Toggle full-view logs                             | Aggregated project logs (full view) |
| `e` | Exec shell (`bash`→`sh`)                          | —                                 |
| `E` | Exec with a custom command and/or user (`-u`), pre-filled with the detected shell | — |
| `t` | Toggle a `docker top` running-process snapshot in the detail card | — |
| `C` | Copy files in/out of the container (`docker cp`), via a source/destination prompt | — |
| `O` | Open a published port in the browser              | —                                 |
| `R` | Reveal / mask secret-looking environment variables | —                                |
| `B` | Rebuild image from source + recreate this container (Compose services only; skipped for image-only services, e.g. `postgres`), streamed live | — |
| `ctrl+u` | Compose **up** — brings the whole project up (`docker compose up -d`) | Compose **up** — brings the whole project up |
| `ctrl+k` | Compose **down** — tears the whole project down (confirmed) | Compose **down** — tears the whole project down |
| `space` | Mark for bulk action                          | Collapse / expand project group  |

## Images / Volumes / Networks tabs

Like the container keys, these are tab-scoped — each acts on the focused row of its tab (and no-ops with a hint elsewhere). `+` is shared: it creates/pulls whatever the active tab holds.

| Key     | Tab       | Action                                                             |
|---------|-----------|--------------------------------------------------------------------|
| `enter` | Images, Volumes, Networks | **Jump to the related container** — straight there if one container uses it, a picker if several |
| `+`     | Images    | **Pull** an image (`name:tag`) with a live progress view           |
| `+`     | Volumes   | **Create** a volume (name / driver / labels prompt)                |
| `+`     | Networks  | **Create** a network (name / driver / subnet prompt)               |
| `h`     | Images    | **Layer history** (`docker history`) — per-layer command + size    |
| `y`     | Images    | **Tag** the selected image (repository / tag prompt)               |
| `a`     | Images    | **Mark all dangling** images — then `d` removes them as a batch    |
| `b`     | Volumes   | **Size on disk** for the selected volume (on-demand; it's slow)    |
| `v`     | Networks  | **Connect** a container to the network (pick from a list)          |
| `m`     | Networks  | **Disconnect** a container from the network (pick from a list)     |

## Logs

The side column streams the focused container's logs (or a Compose project's, merged and colour-coded per service) as you move the cursor; turn that off with `side_logs = false` under `[ui]` in the config. Press `l` for the full-view log. These keys work while logs are on screen:

| Key       | Action                                                           |
|-----------|--------------------------------------------------------------------|
| `f`       | Toggle live log follow (pause / resume)                          |
| `/`       | Filter to matching lines; matches are highlighted (Esc to clear) |
| `n` / `N` | Jump to next / previous match (with a `k/N` counter in the header) |
| `T`       | Show / hide timestamps                                           |
| `o`       | Log options — tail depth (100 / 500 / 5000 / all) and a `--since` window |
| `W`       | Toggle line wrap (for long JSON lines)                           |
| `g` / `G` | Jump to top / bottom of the buffer                               |
| `c`       | Clear the log buffer                                             |
| `X`       | Export the buffer to a file (`~/.local/share/docksurf/exports/`) |
| `l` / `Esc` | Close the full-view log, return to the list                    |

**Mouse drag-to-select**: drag over log text to highlight it, then `Ctrl+C` to copy — Textual's log widget has no built-in selection support, so DockSurf implements it directly.

## Prune screen

`P` opens a full-screen view of what Docker could reclaim: a disk-usage summary, six targets — stopped containers, dangling images, unused images, unused networks, orphaned volumes and the build cache — and, beside them, a preview of the exact items in the focused target. It opens on the volumes target when your cursor was on the Orphaned group. The build cache can only be cleared as a whole (Docker has no per-entry prune), so its items toggle together and the age filter becomes an `until` filter.

| Key       | Action                                                          |
|-----------|------------------------------------------------------------------|
| `space`   | Tick the target or item under the cursor                         |
| `a`       | Tick everything in the focused target                            |
| `S`       | Tick every safe target (nothing of value is lost)                |
| `A`       | Cycle the age filter: all → 7 days → 30 days                     |
| `i`       | Inspect the focused item                                         |
| `enter`   | Prune what is ticked                                             |
| `y` / `n` | Confirm / cancel (when `confirm.prune` is on)                    |
| `tab`     | Switch between targets and preview (compact: flip the one visible pane) |
| `P`       | After a run, prune again                                         |
| `?`       | Help (leads with these keys)                                     |
| `esc`     | Back                                                             |

Confirmations (delete, Compose down, service rebuild, prune) can each be switched off under `[confirm]` in `config.toml`. In a confirmation box, `y` confirms and `n` or `Esc` cancels; **No** is focused when it opens, so a stray `Enter` never deletes anything.

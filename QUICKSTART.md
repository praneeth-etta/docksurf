# Quickstart

Get DockSurf running in a couple of minutes.

## 1. Install

From [PyPI](https://pypi.org/project/docksurf/):

```bash
pip install docksurf
```

Or without installing, via [`uvx`](https://docs.astral.sh/uv/guides/tools/):

```bash
uvx docksurf
```

Download a standalone binary for your OS from the [latest release](https://github.com/praneeth-etta/docksurf/releases/latest) — `chmod +x` it (Linux/macOS) and run it; on Windows just run the `.exe`.

From source (development, or an unreleased change):

```bash
git clone <repo>
cd docksurf

uv venv && source .venv/bin/activate
uv pip install -e .

docksurf
```

Or without installing:

```bash
uv run python -m docksurf_py.app
```

## 2. Launch

```bash
docksurf
```

By default DockSurf connects to whatever your active `docker context` points at — same precedence the `docker` CLI itself uses: `DOCKER_HOST` → active context → default socket.

To connect elsewhere for a single run, without touching your global `docker context`:

```bash
docksurf --host tcp://remote-host:2375   # a specific daemon endpoint
docksurf --context my-context            # a named context, this run only
docksurf --config ~/alt-config.toml      # a non-default config.toml
```

## 3. First things to try

- `↑` / `↓` and `Tab` — move around the table and switch between Containers / Images / Volumes / Networks tabs (or jump straight there with `1`-`4`)
- Select a running container and watch the side column — its detail card, live CPU/mem/net sparklines and logs follow your cursor. (On a narrow terminal, under 120×30, the side column is hidden: press `z` to see it.)
- `l` — open the selected container's logs full-view (`l` or `Esc` to close)
- `/` — search / filter the current tab; `F` — cycle its status chip (running / stopped / failed on Containers)
- `s` / `S` / `x` — stop / start / restart the focused container
- `space` then `d` — mark a few rows and delete them as a batch
- On the Images, Volumes or Networks tab, `enter` — jump to the container that uses the focused row
- `P` — the prune screen: preview exactly what would be removed, then tick targets and `enter`
- `M` — cycle the theme
- `?` — the full help screen; your fallback whenever you forget a key

## 4. Configure (optional)

The first run writes a commented `config.toml` to your OS config directory (`~/.config/docksurf/config.toml` on Linux). It sets the default log tail/`--since`, which confirmations to ask, and whether the side column streams logs. See [Configuration](README.md#configuration).

## 5. Go deeper

- [KEYBINDINGS.md](KEYBINDINGS.md) — every key, every tab, the logs, the prune screen
- [README.md](README.md) — highlights, tabs, configuration, architecture, Docker contexts (including remote hosts), logging

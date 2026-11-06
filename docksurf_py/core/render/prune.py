"""Markup and renderables for the Prune screen: the targets list, the preview of
the focused target, the "selected" strip in its four states (browse, confirm,
running, done), the disk panel and the bars. Pure: the tui paints what these
return.
"""

from typing import NamedTuple, Sequence

from rich.console import Group, RenderableType
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from docksurf_py.core.docker.format import _format_age, format_size
from docksurf_py.core.models import SystemDf
from docksurf_py.core.render.markup import truncate
from docksurf_py.core.render.observability import render_df_bars
from docksurf_py.core.render.palette import Palette, fg, key_chip, pill
from docksurf_py.core.render.volumes import volume_name_cell
from docksurf_py.core.state.prune import (
    AGE_STEPS,
    BUILD_CACHE,
    DANGLING,
    DATA,
    NETWORKS,
    REPULL,
    SAFE,
    TARGET_BY_KEY,
    TARGETS,
    VOLUMES,
    Candidate,
    PruneReport,
    PruneState,
    SelectionSummary,
    TargetSpec,
)
from docksurf_py.core.types import SafeMarkup

PENDING = "· · ·"

# The mode the screen is in, for the footer and the strip.
BROWSE = "browse"
CONFIRM = "confirm"
RUNNING = "running"
DONE = "done"


def _cells(markup: str) -> int:
    return Text.from_markup(markup).cell_len


def age_text(seconds: int | None) -> str:
    """`9d`, `3mo`, `12m`; `—` when unknown."""
    if seconds is None:
        return "—"
    return _format_age(seconds).removesuffix(" ago")


def size_text(size: int | None) -> str:
    return PENDING if size is None else format_size(size)


# --- Targets list ----------------------------------------------------------------

# Columns of the targets table after the gutter, and which are right-aligned.
TARGET_COLUMNS: tuple[str, ...] = ("", "TARGET", "COUNT", "SIZE", "RISK")
TARGET_RIGHT: frozenset[str] = frozenset({"COUNT", "SIZE"})


def check_cell(state: str, p: Palette, *, dim: bool = False) -> SafeMarkup:
    """`[x]` all, `[-]` some, `[ ]` none ticked."""
    if state == "all":
        return fg(p, "accent", "[x]")
    if state == "some":
        return fg(p, "accent", "[-]")
    return fg(p, "faint" if dim else "muted", "[ ]")


def _risk_cell(
    spec: TargetSpec, empty: bool, pending: bool, p: Palette, compact: bool
) -> SafeMarkup:
    """`✓ safe` / `~ re-pull needed` / `! data loss`; just the glyph when compact."""
    if pending:
        return fg(p, "muted", "…" if compact else "computing…")
    if empty:
        return fg(p, "muted", "—" if compact else "nothing to prune")
    if spec.risk == SAFE:
        return fg(p, "success", "✓" if compact else "✓ safe")
    if spec.risk == REPULL:
        return fg(p, "warning", "~" if compact else "~ re-pull needed")
    return fg(p, "error", "!" if compact else "! data loss")


def target_cells(
    state: PruneState, spec: TargetSpec, p: Palette, compact: bool = False
) -> list[SafeMarkup]:
    """`[check, name, count, size, risk]` for one row of the targets table."""
    summary = state.target_summary(spec.key)
    pending = spec.key in state.pending
    empty = summary.count == 0 and not pending
    ticked = len(state.selected(spec.key))
    check = check_cell(state.target_state(spec.key), p, dim=empty)
    name = fg(p, "muted" if empty else "foreground", spec.label)
    if pending:
        count = fg(p, "muted", PENDING)
    elif state.target_state(spec.key) == "some":
        count = fg(p, "foreground", f"{ticked}/{summary.count}")
    else:
        count = fg(p, "muted" if empty else "foreground", str(summary.count))
    if pending:
        size = fg(p, "muted", PENDING)
    elif not spec.sized:
        size = fg(p, "muted", "—")
    elif empty:
        size = fg(p, "muted", "0B")
    elif summary.unknown and not summary.size_bytes:
        size = fg(p, "muted", PENDING)
    else:
        approx = "≥ " if summary.unknown else ""
        size = fg(p, "foreground", approx + format_size(summary.size_bytes))
    return [check, name, count, size, _risk_cell(spec, empty, pending, p, compact)]


def targets_legend(p: Palette) -> SafeMarkup:
    return SafeMarkup(
        f"{fg(p, 'accent', '[x]')}{fg(p, 'muted', ' all items   ')}"
        f"{fg(p, 'accent', '[-]')}{fg(p, 'muted', ' some items   ')}"
        f"{fg(p, 'muted', '[ ] none')}\n\n"
        + fg(
            p,
            "muted",
            "Risky targets start unticked. Orphaned volumes pre-select "
            "anonymous volumes only; named ones usually hold data you meant "
            "to keep.",
        )
    )


def targets_hint(p: Palette) -> SafeMarkup:
    return SafeMarkup(
        f"{key_chip(p, 'S')}{fg(p, 'muted', ' select all safe   ')}"
        f"{key_chip(p, 'space')}{fg(p, 'muted', ' toggle target')}"
    )


# --- Preview ----------------------------------------------------------------------

_DETAIL_HEADER = {
    "containers": "IMAGE",
    DANGLING: "TAG",
    "unused_images": "ID",
    NETWORKS: "DRIVER",
    VOLUMES: "PROJECT",
    BUILD_CACHE: "TYPE",
}
PREVIEW_RIGHT: frozenset[str] = frozenset({"SIZE", "AGE"})
_NAME_WIDTH = 34


def preview_columns(target: str) -> tuple[str, ...]:
    """Header labels of the preview table after the gutter."""
    return ("", "NAME", _DETAIL_HEADER[target], "SIZE", "AGE")


def preview_cells(state: PruneState, c: Candidate, p: Palette) -> list[SafeMarkup]:
    """`[check, name, detail, size, age]` for one preview row."""
    check = check_cell("all" if state.is_ticked(c) else "none", p)
    if c.target == VOLUMES:
        name = volume_name_cell(c.item, p, _NAME_WIDTH)
    else:
        name = fg(p, "strong", truncate(c.name, _NAME_WIDTH, middle=True))
    detail = fg(p, "foreground" if c.detail != "—" else "muted", c.detail)
    if not TARGET_BY_KEY[c.target].sized:
        size = fg(p, "muted", "—")
    else:
        size = fg(
            p,
            "muted" if c.size_bytes is None else "foreground",
            size_text(c.size_bytes),
        )
    return [check, name, detail, size, fg(p, "muted", age_text(c.age_seconds))]


def preview_title(state: PruneState, spec: TargetSpec, p: Palette) -> SafeMarkup:
    visible = state.visible(spec.key)
    chosen = state.selected(spec.key)
    known = state.selected_bytes(spec.key)
    unknown = any(c.size_bytes is None for c in chosen)
    size = ""
    if chosen and (known or not unknown):
        size = f" · {'≥ ' if unknown else ''}{format_size(known)}"
    return SafeMarkup(
        f"[bold {p.strong}]{escape(spec.label.lower())}[/]"
        + fg(p, "muted", f" · {len(chosen)} of {len(visible)} selected{size}")
    )


def age_line(state: PruneState, p: Palette) -> SafeMarkup:
    """`age  [ all ]  older than 7d   older than 30d   A cycle`."""
    parts: list[str] = [fg(p, "muted", "age  ")]
    for step in AGE_STEPS:
        label = "all" if step is None else f"older than {step}d"
        if step == state.age_days:
            parts.append(pill(p, label, "primary"))
        else:
            parts.append(fg(p, "muted", f" {label} "))
        parts.append("  ")
    parts.append(key_chip(p, "A"))
    parts.append(fg(p, "muted", " cycle"))
    return SafeMarkup("".join(parts))


_BANNERS = {
    DATA: "! Removes the volume and everything stored in it. This cannot be undone.",
    REPULL: "~ Removes the image once its last tag goes; pull it again to get it back.",
    BUILD_CACHE: "Docker clears the build cache as a whole; entries can't be picked.",
}


def banner(spec: TargetSpec, p: Palette) -> SafeMarkup:
    """The warning line above the preview ("" for targets that need none)."""
    text = _BANNERS.get(spec.key) or _BANNERS.get(spec.risk, "")
    if not text:
        return SafeMarkup("")
    if spec.risk == DATA:
        return SafeMarkup(f"[{p.error} on {p.surface}] {escape(text)} [/]")
    return fg(p, "warning" if spec.risk == REPULL else "muted", text)


def preview_hint(spec: TargetSpec, p: Palette) -> SafeMarkup:
    parts = []
    if spec.per_item:
        parts.append(f"{key_chip(p, 'space')}{fg(p, 'muted', ' toggle item   ')}")
    else:
        parts.append(f"{key_chip(p, 'space')}{fg(p, 'muted', ' toggle all   ')}")
    parts.append(f"{key_chip(p, 'a')}{fg(p, 'muted', ' select all in target')}")
    if spec.per_item:
        parts.append(f"   {key_chip(p, 'i')}{fg(p, 'muted', ' inspect item')}")
    return SafeMarkup("".join(parts))


# --- Disk panel ---------------------------------------------------------------------


def disk_panel(
    df: SystemDf | None, p: Palette, width: int, *, bars: bool = True
) -> RenderableType:
    """Headline totals over the per-category bars (the headline alone when
    `bars` is off, for the compact layout)."""
    if df is None or not df.entries:
        return Text.from_markup(fg(p, "muted", f"computing disk usage…  {PENDING}"))
    head = (
        f"[bold {p.strong}]{escape(format_size(df.total_size))}[/]"
        + fg(p, "muted", " on disk     ")
        + f"[bold {p.warning}]{escape(format_size(df.total_reclaimable))}[/]"
        + fg(p, "muted", " reclaimable     ")
        + fg(p, "success", "■")
        + fg(p, "muted", " in use   ")
        + fg(p, "warning", "■")
        + fg(p, "muted", " reclaimable")
    )
    if not bars:
        return Text.from_markup(head)
    return Group(
        Text.from_markup(head),
        Text(""),
        render_df_bars(df, p, width, reclaim_word="reclaimable"),
    )


# --- The strip ------------------------------------------------------------------------


class Strip(NamedTuple):
    """The framed line under the lists: its title, body and the palette role of
    its border (`warning`, `error`, `primary`, `success`)."""

    title: SafeMarkup
    body: RenderableType
    border: str


def _two_sides(left: str, right: str) -> Table:
    grid = Table.grid(expand=True, padding=(0, 2, 0, 0))
    grid.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    grid.add_column(justify="right", no_wrap=True)
    grid.add_row(Text.from_markup(left), Text.from_markup(right))
    return grid


def selection_text(
    summary: SelectionSummary, p: Palette, *, data_words: bool = False
) -> SafeMarkup:
    """`13 containers · 1 network · 142 cache entries · 6 volumes (data)`."""
    if summary.is_empty:
        return fg(p, "muted", "Nothing selected")
    parts = []
    for spec in TARGETS:
        n = summary.counts.get(spec.key)
        if not n:
            continue
        noun = spec.noun if n == 1 else spec.plural
        text = f"{n} {noun}"
        if spec.key == VOLUMES:
            tail = " with data" if data_words else " (data)"
            parts.append(fg(p, "foreground", text) + fg(p, "error", tail))
        else:
            parts.append(fg(p, "foreground", text))
    return SafeMarkup(fg(p, "muted", " · ").join(parts))


def _frees_text(summary: SelectionSummary, p: Palette) -> SafeMarkup:
    if summary.is_empty:
        return SafeMarkup("")
    if not summary.estimated_bytes and summary.unknown_sizes:
        return fg(p, "muted", "size not computed yet")
    approx = "at least " if summary.unknown_sizes else "about "
    return SafeMarkup(
        fg(p, "muted", f"frees {approx}")
        + f"[bold {p.warning}]{escape(format_size(summary.estimated_bytes))}[/]"
    )


def selected_strip(state: PruneState, p: Palette) -> Strip:
    summary = state.summary()
    return Strip(
        SafeMarkup(f"[bold {p.warning}]selected[/]"),
        _two_sides(selection_text(summary, p), _frees_text(summary, p)),
        "warning",
    )


def confirm_strip(state: PruneState, p: Palette) -> Strip:
    summary = state.summary()
    est = _frees_text(summary, p)
    left = selection_text(summary, p, data_words=True)
    if est:
        left = SafeMarkup(f"{left}  {fg(p, 'muted', '≈')} {est}")
    right = (
        f"[{p.background} on {p.error}] y [/]{fg(p, 'muted', ' prune   ')}"
        f"{key_chip(p, 'n')}{fg(p, 'muted', ' cancel')}"
    )
    return Strip(
        SafeMarkup(f"[bold {p.error}]prune?[/]"), _two_sides(left, right), "error"
    )


def running_strip(index: int, total: int, label: str, p: Palette, width: int) -> Strip:
    """`pruning · 3 of 4 targets` over a progress bar and the current target."""
    suffix = f"  {label}…"
    bar_width = max(width - len(suffix) - 1, 4)
    done = round(bar_width * max(index - 1, 0) / max(total, 1))
    bar = fg(p, "primary", "━" * done) + fg(p, "faint", "━" * (bar_width - done))
    return Strip(
        SafeMarkup(
            f"[bold {p.primary}]pruning[/]"
            + fg(p, "muted", f" · {index} of {total} targets")
        ),
        Text.from_markup(bar + fg(p, "muted", suffix)),
        "primary",
    )


# --- Result -------------------------------------------------------------------------


def _result_note(skipped: Sequence[tuple[str, str]], failed, p: Palette) -> str:
    notes = []
    if skipped:
        name, reason = skipped[0]
        more = f" +{len(skipped) - 1} more" if len(skipped) > 1 else ""
        notes.append(
            fg(
                p,
                "warning",
                f"{truncate(name, 14, middle=True)} skipped: {reason}{more}",
            )
        )
    if failed:
        name, message = failed[0]
        more = f" +{len(failed) - 1} more" if len(failed) > 1 else ""
        notes.append(
            fg(p, "error", f"{truncate(name, 14, middle=True)} failed: {message}{more}")
        )
    return "  ".join(notes)


def result_strip(
    report: PruneReport,
    df: SystemDf | None,
    p: Palette,
    width: int,
    *,
    bars: bool = True,
) -> Strip:
    """`✓ reclaimed 18.4 GB · estimated 18.7 GB`, one row per target, then the
    refreshed disk bars."""
    clean = all(r.ok for r in report.results)
    role = "success" if clean else "warning"
    glyph = "✓" if clean else "!"
    if report.actual_bytes is not None:
        title = (
            f"[bold {getattr(p, role)}]{glyph} reclaimed "
            f"{escape(format_size(report.actual_bytes))}[/]"
            + fg(p, "muted", f" · estimated {format_size(report.estimated_bytes)}")
        )
    else:
        title = (
            f"[bold {getattr(p, role)}]{glyph} freed about "
            f"{escape(format_size(report.reclaimed_bytes))}[/]"
            + fg(p, "muted", " · estimated")
        )
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, width=1)
    grid.add_column(no_wrap=True, min_width=22)
    grid.add_column(no_wrap=True, min_width=16)
    grid.add_column(overflow="ellipsis")
    for r in report.results:
        mark = fg(p, "success", "✓") if r.ok else fg(p, "warning", "!")
        size = (
            fg(p, "muted", format_size(r.reclaimed_bytes))
            if r.reclaimed_bytes
            else fg(p, "muted", "—")
        )
        note = _result_note(r.skipped, r.failed, p)
        grid.add_row(
            Text.from_markup(mark),
            Text.from_markup(fg(p, "foreground", r.label)),
            Text.from_markup(fg(p, "foreground", f"{r.removed} removed")),
            Text.from_markup(size + ("  " + note if note else "")),
        )
    parts: list[RenderableType] = [grid]
    if bars and df is not None and df.entries:
        parts += [Text(""), render_df_bars(df, p, width, reclaim_word="reclaimable")]
    return Strip(SafeMarkup(title), Group(*parts), role)


# --- Chrome -------------------------------------------------------------------


def top_bar_markup(context: str, live: bool, p: Palette, width: int) -> SafeMarkup:
    """`◆ docksurf › prune   reclaim disk space        context default  ● live`."""
    left = (
        f"[bold {p.background} on {p.accent}] ◆ docksurf [/]"
        + fg(p, "muted", "  ›  ")
        + f"[bold {p.strong}]prune[/]"
        + fg(p, "muted", "   reclaim disk space")
    )
    conn = fg(p, "success", "● live") if live else fg(p, "error", "○ offline")
    chip = f"[{p.strong} on {p.panel}] {escape(context)} [/]" if context else ""
    right = f"{fg(p, 'muted', 'context ')}{chip}   {conn}" if context else conn
    pad = width - _cells(left) - _cells(right)
    if pad < 1:
        right = conn
        pad = max(width - _cells(left) - _cells(right), 1)
    return SafeMarkup(left + " " * pad + right)


_BROWSE_HINTS: tuple[tuple[str, str, str], ...] = (
    ("enter", "prune selected", "prune"),
    ("a", "select all", "all"),
    ("S", "all safe", "safe"),
    ("A", "age filter", "age"),
    ("tab", "switch pane", "pane"),
    ("esc", "back", "back"),
)
_ESSENTIAL = ("enter", "tab", "esc")


def _hints_markup(hints: Sequence[tuple[str, str]], p: Palette) -> str:
    return "  ".join(
        f"{key_chip(p, k)}{fg(p, 'muted', ' ' + label)}" for k, label in hints
    )


def footer_markup(mode: str, confirm_on: bool, p: Palette, width: int) -> SafeMarkup:
    """The key hints for the screen's mode. In browse mode they thin out as the
    line narrows: full labels with the `confirm_prune` flag on the right, then
    short labels, then only the essentials."""
    if mode == CONFIRM:
        return SafeMarkup(_hints_markup([("y", "prune"), ("n", "cancel")], p))
    if mode == RUNNING:
        return fg(p, "muted", "pruning… please wait")
    if mode == DONE:
        return SafeMarkup(_hints_markup([("esc", "back"), ("P", "prune again")], p))
    full = _hints_markup([(k, long) for k, long, _ in _BROWSE_HINTS], p)
    right = fg(p, "muted", f"confirm_prune = {'on' if confirm_on else 'off'}")
    if _cells(full) + 2 + _cells(right) <= width:
        pad = width - _cells(full) - _cells(right)
        return SafeMarkup(full + " " * pad + right)
    if _cells(full) <= width:
        return SafeMarkup(full)
    short = _hints_markup([(k, brief) for k, _, brief in _BROWSE_HINTS], p)
    if _cells(short) <= width:
        return SafeMarkup(short)
    return SafeMarkup(
        _hints_markup(
            [(k, brief) for k, _, brief in _BROWSE_HINTS if k in _ESSENTIAL], p
        )
    )


def spec_for(target: str) -> TargetSpec:
    return TARGET_BY_KEY[target]

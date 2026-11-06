"""PruneScreen — the full-screen prune picker: disk usage, a list of targets, a
preview of the focused target and the strip that confirms and reports.

Display and input only. The decisions (what is a candidate, what is ticked, what
a run does) live in `core.state.prune`, the markup in `core.render.prune`; this
screen holds a `PruneState`, repaints from it and hands the run to the caller
through `on_run` (the handler plans and executes it off the UI thread, then
calls `show_progress` / `show_result` back).
"""

from collections.abc import Callable, Mapping, Sequence

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.coordinate import Coordinate
from textual.events import Key, Resize
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

from docksurf_py.core.models import SystemDf
from docksurf_py.core.render.palette import Palette
from docksurf_py.core.render.prune import (
    BROWSE,
    CONFIRM,
    DONE,
    PREVIEW_RIGHT,
    RUNNING,
    TARGET_COLUMNS,
    TARGET_RIGHT,
    Strip,
    age_line,
    banner,
    confirm_strip,
    disk_panel,
    footer_markup,
    preview_cells,
    preview_columns,
    preview_hint,
    preview_title,
    result_strip,
    running_strip,
    selected_strip,
    target_cells,
    targets_hint,
    targets_legend,
    top_bar_markup,
)
from docksurf_py.core.state.prune import (
    TARGET_BY_KEY,
    TARGETS,
    Candidate,
    PruneReport,
    PruneState,
)
from docksurf_py.core.state.view import COMPACT_BELOW_HEIGHT, COMPACT_BELOW_WIDTH
from docksurf_py.tui.ids import (
    PRUNE_AGE_ID,
    PRUNE_BANNER_ID,
    PRUNE_BOTTOM_ID,
    PRUNE_DISK_ID,
    PRUNE_LEGEND_ID,
    PRUNE_MAIN_ID,
    PRUNE_PREVIEW_HINT_ID,
    PRUNE_PREVIEW_ID,
    PRUNE_PREVIEW_PANEL_ID,
    PRUNE_STRIP_ID,
    PRUNE_TARGETS_HINT_ID,
    PRUNE_TARGETS_ID,
    PRUNE_TARGETS_PANEL_ID,
    PRUNE_TOP_ID,
)
from docksurf_py.tui.widgets.markup_bar import MarkupBar

# Result of the screen: "again" asks the caller to reopen it with fresh data.
AGAIN = "again"

_STRIP_CLASSES = ("-warning", "-error", "-primary", "-success")


class PruneList(DataTable):
    """A row-cursor `DataTable` with a `▌` gutter on the cursor row, rebuilt in
    one call and updated cell by cell. Rows have no keys: callers index into
    their own list by `cursor_row`."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("cursor_type", "row")
        super().__init__(*args, **kwargs)
        self.identities: list[str] = []
        self._gutter: int | None = None
        self._primary = "#7aa2f7"

    def load(
        self,
        columns: Sequence[str],
        right: frozenset[str],
        rows: Sequence[tuple[str, Sequence[str]]],
        primary: str,
    ) -> None:
        """Replace the table's content with `(identity, cells)` rows (markup),
        keeping the cursor on the row with the same identity."""
        self._primary = primary
        keep = (
            self.identities[self.cursor_row]
            if 0 <= self.cursor_row < len(self.identities)
            else None
        )
        scroll = self.scroll_y
        self.clear(columns=True)
        self._gutter = None
        self.add_column("", width=1)
        for col in columns:
            self.add_column(Text(col, justify="right") if col in right else col)
        self._right = right
        self._columns = tuple(columns)
        self.identities = [identity for identity, _ in rows]
        for _, cells in rows:
            self.add_row("", *self._texts(cells))
        if keep in self.identities:
            self.move_cursor(row=self.identities.index(keep), animate=False)
        self.scroll_to(y=scroll, animate=False)
        self.paint_gutter()

    def _texts(self, cells: Sequence[str]) -> list[Text]:
        return [
            Text.from_markup(cell, justify="right" if col in self._right else "left")
            for col, cell in zip(self._columns, cells)
        ]

    def set_row(self, index: int, cells: Sequence[str]) -> None:
        """Repaint one row's cells in place."""
        if not 0 <= index < self.row_count:
            return
        for offset, text in enumerate(self._texts(cells), start=1):
            self.update_cell_at(Coordinate(index, offset), text, update_width=True)

    def paint_gutter(self) -> None:
        """Move the `▌` to the cursor row."""
        if not self.row_count:
            return
        row = self.cursor_row
        if self._gutter is not None and self._gutter != row:
            if self._gutter < self.row_count:
                self.update_cell_at(Coordinate(self._gutter, 0), "")
        self.update_cell_at(
            Coordinate(row, 0), Text.from_markup(f"[{self._primary}]▌[/]")
        )
        self._gutter = row


class PruneScreen(ModalScreen[str | None]):
    """Pick what to prune, see exactly what goes, confirm, watch it run.

    Keys: `space` ticks the target or item under the cursor, `a` ticks all of
    the focused target, `S` all the safe targets, `A` cycles the age filter,
    `i` inspects the focused item, `enter` prunes, `tab` switches pane and
    `esc` leaves. Dismisses with `None`, or `AGAIN` after a finished run.
    """

    BINDINGS = [
        Binding("tab", "switch_pane", show=False),
        Binding("shift+tab", "switch_pane", show=False),
    ]

    def __init__(
        self,
        state: PruneState,
        palette: Palette,
        *,
        context: str,
        live: bool,
        confirm_on: bool,
        df: SystemDf | None,
        on_run: Callable[[PruneState], None],
        on_inspect: Callable[[Candidate], None] | None = None,
        on_help: Callable[[], None] | None = None,
        initial_target: str = TARGETS[0].key,
    ) -> None:
        super().__init__()
        self.state = state
        self._p = palette
        self._context_name = context
        self._connected = live
        self._confirm_on = confirm_on
        self._df = df
        self._on_run = on_run
        self._on_inspect = on_inspect
        self._on_help = on_help
        self._mode = BROWSE
        self._focus_target = initial_target
        self._progress: tuple[int, int, str] = (0, 0, "")
        self._report: PruneReport | None = None
        # The candidates shown in the preview table, row by row.
        self._rows: list[Candidate] = []
        # Set once the screen is leaving: a worker's late result must not
        # repaint widgets that are already being removed.
        self._closed = False
        # Set once mounted: results that arrive earlier only update the state,
        # which `on_mount` then paints.
        self._ready = False
        # Narrow or short terminal: one pane at a time, disk headline only.
        self._compact = False
        self._show_preview = False
        # Data that arrived while the y/n prompt was up, applied once it closes:
        # what the user confirmed must be exactly what runs.
        self._deferred: (
            tuple[Mapping[str, list[Candidate]], Sequence[str], SystemDf | None] | None
        ) = None

    @property
    def _paintable(self) -> bool:
        return self._ready and not self._closed

    def _close(self, result: str | None) -> None:
        self._closed = True
        self.dismiss(result)

    # --- Layout ----------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield MarkupBar(id=PRUNE_TOP_ID)
        yield Static(id=PRUNE_DISK_ID, classes="panel")
        with Horizontal(id=PRUNE_MAIN_ID):
            with Vertical(id=PRUNE_TARGETS_PANEL_ID, classes="panel"):
                yield PruneList(id=PRUNE_TARGETS_ID)
                yield Static(id=PRUNE_LEGEND_ID)
                yield Static(id=PRUNE_TARGETS_HINT_ID)
            with Vertical(id=PRUNE_PREVIEW_PANEL_ID, classes="panel"):
                yield Static(id=PRUNE_AGE_ID)
                yield Static(id=PRUNE_BANNER_ID)
                yield PruneList(id=PRUNE_PREVIEW_ID)
                yield Static(id=PRUNE_PREVIEW_HINT_ID)
        yield Static(id=PRUNE_STRIP_ID, classes="panel -warning")
        yield MarkupBar(id=PRUNE_BOTTOM_ID)

    def on_mount(self) -> None:
        p = self._p
        self.query_one(f"#{PRUNE_DISK_ID}").border_title = "disk · docker system df"
        self.query_one(
            f"#{PRUNE_DISK_ID}"
        ).border_subtitle = "bars are share of each category, not of the disk"
        targets_panel = self.query_one(f"#{PRUNE_TARGETS_PANEL_ID}")
        targets_panel.border_title = Text.from_markup(
            f"[bold {p.strong}]targets[/][{p.muted}] · {len(TARGETS)}[/]"
        )
        self.query_one(f"#{PRUNE_TOP_ID}", MarkupBar).set_builder(
            lambda w: top_bar_markup(self._context_name, self._connected, self._p, w)
        )
        targets = self.query_one(f"#{PRUNE_TARGETS_ID}", PruneList)
        targets.focus()
        self._set_compact(
            self.size.width < COMPACT_BELOW_WIDTH
            or self.size.height < COMPACT_BELOW_HEIGHT
        )
        self._paint_all()
        keys = [spec.key for spec in TARGETS]
        if self._focus_target in keys:
            targets.move_cursor(row=keys.index(self._focus_target), animate=False)
        self._ready = True

    def on_resize(self, event: Resize) -> None:
        if not self._ready:
            return
        compact = (
            event.size.width < COMPACT_BELOW_WIDTH
            or event.size.height < COMPACT_BELOW_HEIGHT
        )
        if compact != self._compact:
            self._set_compact(compact)
            self._load_targets()
            self._load_preview()
        self._paint_disk()
        self._paint_strip()
        self._paint_footer()

    def _set_compact(self, compact: bool) -> None:
        self._compact = compact
        self.set_class(compact, "-compact")
        if compact:
            # Show whichever pane has focus, so the focused table never ends up
            # hidden (which would leave nothing focused).
            preview = self.query_one(f"#{PRUNE_PREVIEW_ID}", PruneList)
            self._show_preview = self.focused is preview
            self.set_class(self._show_preview, "-show-preview")
        else:
            self._show_preview = False
            self.remove_class("-show-preview")

    def action_switch_pane(self) -> None:
        """`tab`: wide, move between the targets and the preview; compact, flip
        which one of the two fills the screen."""
        if self._mode != BROWSE:
            return
        if self._compact:
            self._show_preview = not self._show_preview
            self.set_class(self._show_preview, "-show-preview")
        else:
            on_targets = self.focused is self.query_one(f"#{PRUNE_TARGETS_ID}")
            self._show_preview = on_targets
        target = PRUNE_PREVIEW_ID if self._show_preview else PRUNE_TARGETS_ID
        self.query_one(f"#{target}", PruneList).focus()

    # --- Painting --------------------------------------------------------------

    def _paint_all(self) -> None:
        self._paint_disk()
        self._load_targets()
        self._load_preview()
        self._paint_strip()
        self._paint_footer()

    def _width(self, widget_id: str) -> int:
        widget = self.query_one(f"#{widget_id}")
        return widget.content_size.width or max(self.size.width - 4, 20)

    def _paint_disk(self) -> None:
        self.query_one(f"#{PRUNE_DISK_ID}", Static).update(
            disk_panel(
                self._df,
                self._p,
                self._width(PRUNE_DISK_ID),
                bars=not self._compact,
            )
        )

    def _target_rows(self) -> list[tuple[str, list[str]]]:
        return [
            (spec.key, list(target_cells(self.state, spec, self._p, self._compact)))
            for spec in TARGETS
        ]

    def _load_targets(self) -> None:
        self.query_one(f"#{PRUNE_TARGETS_ID}", PruneList).load(
            TARGET_COLUMNS, TARGET_RIGHT, self._target_rows(), self._p.primary
        )
        self.query_one(f"#{PRUNE_LEGEND_ID}", Static).update(
            Text.from_markup(targets_legend(self._p))
        )
        self.query_one(f"#{PRUNE_TARGETS_HINT_ID}", Static).update(
            Text.from_markup(targets_hint(self._p))
        )

    def _update_targets(self) -> None:
        table = self.query_one(f"#{PRUNE_TARGETS_ID}", PruneList)
        for index, (_, cells) in enumerate(self._target_rows()):
            table.set_row(index, cells)

    def _load_preview(self) -> None:
        spec = TARGET_BY_KEY[self._focus_target]
        self._rows = self.state.visible(spec.key)
        rows = [
            (c.key, list(preview_cells(self.state, c, self._p))) for c in self._rows
        ]
        self.query_one(f"#{PRUNE_PREVIEW_ID}", PruneList).load(
            preview_columns(spec.key), PREVIEW_RIGHT, rows, self._p.primary
        )
        self._paint_preview_header(spec.key)

    def _paint_preview_header(self, target: str) -> None:
        spec = TARGET_BY_KEY[target]
        p = self._p
        self.query_one(f"#{PRUNE_PREVIEW_PANEL_ID}").border_title = Text.from_markup(
            preview_title(self.state, spec, p)
        )
        self.query_one(f"#{PRUNE_AGE_ID}", Static).update(
            Text.from_markup(age_line(self.state, p))
        )
        warning = banner(spec, p)
        banner_widget = self.query_one(f"#{PRUNE_BANNER_ID}", Static)
        banner_widget.update(Text.from_markup(warning) if warning else "")
        banner_widget.display = bool(warning)
        self.query_one(f"#{PRUNE_PREVIEW_HINT_ID}", Static).update(
            Text.from_markup(preview_hint(spec, p))
        )

    def _current_strip(self) -> Strip:
        width = self._width(PRUNE_STRIP_ID)
        if self._mode == CONFIRM:
            return confirm_strip(self.state, self._p)
        if self._mode == RUNNING:
            index, total, label = self._progress
            return running_strip(index, total, label or "starting", self._p, width)
        if self._mode == DONE and self._report is not None:
            return result_strip(
                self._report, self._df, self._p, width, bars=not self._compact
            )
        return selected_strip(self.state, self._p)

    def _paint_strip(self) -> None:
        strip = self._current_strip()
        widget = self.query_one(f"#{PRUNE_STRIP_ID}", Static)
        widget.border_title = Text.from_markup(strip.title)
        widget.remove_class(*_STRIP_CLASSES)
        widget.add_class(f"-{strip.border}")
        widget.update(strip.body)

    def _paint_footer(self) -> None:
        self.query_one(f"#{PRUNE_BOTTOM_ID}", MarkupBar).set_builder(
            lambda w: footer_markup(self._mode, self._confirm_on, self._p, w)
        )

    def _refresh_selection(self) -> None:
        """After a tick: the targets' checkboxes and counts, the preview's
        checkboxes and title, the strip."""
        self._update_targets()
        table = self.query_one(f"#{PRUNE_PREVIEW_ID}", PruneList)
        for index, c in enumerate(self._rows):
            table.set_row(index, list(preview_cells(self.state, c, self._p)))
        self._paint_preview_header(self._focus_target)
        self._paint_strip()

    # --- Called by the handler (UI thread) ---------------------------------------

    def update_data(
        self,
        candidates: Mapping[str, list[Candidate]],
        pending: Sequence[str],
        df: SystemDf | None,
    ) -> None:
        """New candidates or disk figures arrived (sizes, `system_df`). Held
        back while the y/n prompt is up: new candidates can arrive ticked, and
        `y` must run only what the user was shown."""
        if self._mode == CONFIRM:
            self._deferred = (candidates, pending, df)
            return
        self._df = df
        self.state.set_candidates(candidates, pending)
        if not self._paintable:
            return
        if self._mode in (BROWSE, CONFIRM):
            self._paint_disk()
            self._update_targets()
            self._load_preview()
            self._paint_strip()

    def show_progress(self, index: int, total: int, label: str) -> None:
        self._progress = (index, total, label)
        if self._mode == RUNNING and self._paintable:
            self._paint_strip()

    def show_result(self, report: PruneReport, df: SystemDf | None) -> None:
        self._report = report
        if df is not None:
            self._df = df
        if not self._paintable:
            return
        self._mode = DONE
        self.add_class("-done")
        self._paint_strip()
        self._paint_footer()

    def show_error(self, message: str) -> None:
        """The run couldn't start: back to browsing."""
        self._mode = BROWSE
        self.notify(message, severity="warning")
        self._paint_strip()
        self._paint_footer()

    # --- Input -----------------------------------------------------------------

    def _focused_table(self) -> PruneList | None:
        focused = self.focused
        return focused if isinstance(focused, PruneList) else None

    def _focused_candidate(self) -> Candidate | None:
        table = self._focused_table()
        if table is None or table.id != PRUNE_PREVIEW_ID:
            return None
        if 0 <= table.cursor_row < len(self._rows):
            return self._rows[table.cursor_row]
        return None

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        table = event.data_table
        if not isinstance(table, PruneList):
            return
        table.paint_gutter()
        if table.id == PRUNE_TARGETS_ID and 0 <= table.cursor_row < len(TARGETS):
            target = TARGETS[table.cursor_row].key
            if target != self._focus_target:
                self._focus_target = target
                self._load_preview()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        # Swallowed: a DataTable also posts this when an already-highlighted row
        # is clicked, and a click must never start a prune. `enter` is handled
        # in `on_key` instead.
        event.stop()

    def on_key(self, event: Key) -> None:
        key = event.key
        if key == "question_mark" and self._on_help is not None:
            event.stop()
            self._on_help()
            return
        if self._mode == RUNNING:
            event.stop()
            return
        if self._mode == CONFIRM:
            event.stop()
            if key == "y":
                self._deferred = None
                self._start()
            elif key in ("n", "escape"):
                self._mode = BROWSE
                self._paint_strip()
                self._paint_footer()
                if self._deferred is not None:
                    deferred, self._deferred = self._deferred, None
                    self.update_data(*deferred)
            return
        if self._mode == DONE:
            if key == "escape":
                event.stop()
                self._close(None)
            elif key == "P":
                event.stop()
                self._close(AGAIN)
            return
        if key == "enter":
            event.stop()
            self._request_prune()
        elif key == "escape":
            event.stop()
            if self._compact and self._show_preview:
                self.action_switch_pane()
            else:
                self._close(None)
        elif key == "space":
            event.stop()
            self._toggle()
        elif key == "a":
            event.stop()
            self.state.select_all(self._focus_target)
            self._refresh_selection()
        elif key == "S":
            event.stop()
            self.state.select_all_safe()
            self._refresh_selection()
        elif key == "A":
            event.stop()
            self.state.cycle_age()
            self._update_targets()
            self._load_preview()
            self._paint_strip()
        elif key == "i":
            event.stop()
            candidate = self._focused_candidate()
            if candidate is not None and self._on_inspect is not None:
                self._on_inspect(candidate)

    def _toggle(self) -> None:
        candidate = self._focused_candidate()
        if candidate is not None:
            self.state.toggle_item(candidate)
        else:
            self.state.toggle_target(self._focus_target)
        self._refresh_selection()

    def _request_prune(self) -> None:
        if self._mode != BROWSE:
            return
        if self.state.summary().is_empty:
            self.notify("Nothing selected to prune", severity="warning")
            return
        if self._confirm_on:
            self._mode = CONFIRM
            self._paint_strip()
            self._paint_footer()
        else:
            self._start()

    def _start(self) -> None:
        self._mode = RUNNING
        self._progress = (0, 0, "")
        self._paint_strip()
        self._paint_footer()
        self._on_run(self.state)

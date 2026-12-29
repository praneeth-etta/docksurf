"""LogPane — the side-column log panel, plus LogOptionsScreen for tail/since picking."""

import threading
from collections import deque
from typing import Any, Callable, Iterable, Iterator, Protocol

from rich.cells import cell_len
from rich.markup import escape
from rich.style import Style
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.geometry import Offset
from textual.screen import ModalScreen, Screen
from textual.selection import SelectEnd, Selection, SelectStart, SelectState
from textual.strip import Strip
from textual.timer import Timer
from textual.widget import Widget
from textual.widgets import Button, Input, Label, RichLog, Select

from docksurf_py.core.state.logs import LogBuffer
from docksurf_py.core.types import LogLine, LogOptions
from docksurf_py.tui.ids import (
    BTN_LOG_OPTIONS_CANCEL_ID,
    BTN_LOG_OPTIONS_OK_ID,
    LOG_OPTIONS_SINCE_ID,
    LOG_OPTIONS_TAIL_ID,
    LOG_PANE_SEARCH_ID,
    LOG_PANE_VIEW_ID,
)

# How often the UI drains queued log lines. Batching avoids per-line
# cross-thread dispatch under heavy log traffic, keeping the UI responsive at
# the cost of up to ~50 ms of display latency.
_DRAIN_INTERVAL_SECONDS = 0.05


class LogSource(Protocol):
    """Structural contract for whatever a log stream factory returns.

    Matches `docker.LogStream` without importing it, so the view layer stays
    a leaf module.
    """

    def __iter__(self) -> Iterator[LogLine]: ...
    def stop(self) -> None: ...


def _moved_up(offset: Offset, lines: int) -> Offset:
    """`offset` after the `lines` oldest lines went; (0, 0) if its line did."""
    if offset.y < lines:
        return Offset(0, 0)
    return Offset(offset.x, offset.y - lines)


class SelectableRichLog(RichLog):
    """A `RichLog` with working mouse text selection (drag-select + `Ctrl+C`).

    Upstream `RichLog` inherits `ALLOW_SELECT = True` but implements none of the
    machinery selection needs, so a drag highlights nothing and copies an empty
    (or wrong) region. This mirrors what textual's own `Log` widget does,
    adapted to RichLog's `Strip`-based lines:

    - `render_line` bakes document offsets (`apply_offsets`) into the returned
      strip so the screen ↔ (line, column) mapping is correct even when scrolled.
    - `_render_line` paints the `screen--selection` style over the selected
      column span of each line (splitting the strip with `divide`/`join`).
    - `selection_updated` refreshes so the highlight repaints as the drag moves.
    - `get_selection` reconstructs the selected text from the line strips.

    `self.lines` holds one `Strip` per shown line, so selection operates on
    exactly what's on screen (filtered view included). Selection offsets index
    into `self.lines`, so when `max_lines` trims the oldest strips, `write`
    moves the selection, and the anchor of a drag in progress, up with its text.
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        # The row each write began on, counted from the first row ever written
        # (`_start_line` of them are trimmed). Oldest first, gone ones dropped.
        self.line_starts: deque[int] = deque()

    @property
    def trimmed_rows(self) -> int:
        return self._start_line

    def clear(self) -> Any:
        self.line_starts.clear()
        return super().clear()

    def write(self, *args: Any, **kwargs: Any) -> Any:
        start = self._start_line
        row = start + len(self.lines)
        super().write(*args, **kwargs)
        # A write deferred until the size is known adds no rows yet; it comes
        # back through here when it does.
        if self._start_line + len(self.lines) > row:
            self.line_starts.append(row)
        while len(self.line_starts) > 1 and self.line_starts[1] <= self._start_line:
            self.line_starts.popleft()
        if self._start_line > start:
            self._shift_drag(self._start_line - start)
            self._shift_selection(self._start_line - start)
        return self

    def _shift_drag(self, trimmed: int) -> None:
        """Move the offsets the screen rebuilds a selection from on the next
        mouse move. Private Textual state (8.2.7): there is no public API."""
        state = self.screen._select_state
        if state is None:
            return

        def moved(point: Any) -> Any:
            if point is None or point.content_widget is not self:
                return point
            if point.content_offset is None:
                return point
            return point._replace(
                content_offset=_moved_up(point.content_offset, trimmed)
            )

        start: SelectStart = moved(state.start)
        end: SelectEnd | None = moved(state.end)
        # `set_reactive`: the watcher would restart a drag that has finished.
        self.screen.set_reactive(
            Screen._select_state, SelectState(state.screen_offset, start, end)
        )

    def _shift_selection(self, trimmed: int) -> None:
        selection = self.text_selection
        if selection is None:
            return

        def up(offset: Offset | None) -> Offset | None:
            return None if offset is None else _moved_up(offset, trimmed)

        selections = dict(self.screen.selections)
        if selection.end is not None and selection.end.y < trimmed:
            del selections[self]
        else:
            selections[self] = Selection(up(selection.start), up(selection.end))
        self.screen.selections = selections

    def _render_line(self, y: int, scroll_x: int, width: int) -> Strip:
        selection = self.text_selection
        if selection is None or y >= len(self.lines):
            # No selection → the cached fast path in the base class.
            return super()._render_line(y, scroll_x, width)
        # Paint the selected span onto the full line before cropping, so the
        # highlight survives horizontal scroll the same way the text does.
        full = self.lines[y]
        span = selection.get_span(y)
        if span is not None:
            start, end = span
            # `get_span` returns *character* offsets — Textual converts the
            # mouse's cell position to a character index when the drag
            # happens (see `_compositor.get_widget_and_offset_at`), so that
            # wide characters land on the right side of the cut regardless of
            # cell width. `Strip.divide` instead cuts at *cell* positions, so
            # the character indices must be converted before use or a line
            # with CJK/wide characters would highlight short of the actual
            # selection.
            text = full.text
            char_length = len(text)
            if end == -1:
                end = char_length
            start = max(0, min(start, char_length))
            end = max(0, min(end, char_length))
            if end > start:
                cell_start = cell_len(text[:start])
                cell_end = cell_len(text[:end])
                cell_length = full.cell_length
                parts = full.divide([cell_start, cell_end, cell_length])
                if len(parts) == 3:
                    before, selected, after = parts
                    full = Strip.join(
                        [before, selected.apply_style(self._selection_style), after]
                    )
        return full.crop_extend(scroll_x, scroll_x + width, self.rich_style)

    @property
    def _selection_style(self) -> Style:
        """The highlight style — the `screen--selection` **background only**.

        Dropping the component's foreground keeps every line's own text colour
        (a translucent tint over readable text), and — crucially — stops plain,
        uncoloured log lines from inheriting the selection fg and vanishing.
        Style the tint (e.g. a translucent `background`) via the
        `screen--selection` rule in `app.tcss`."""
        component = self.screen.get_component_rich_style("screen--selection")
        return Style(bgcolor=component.bgcolor) if component.bgcolor else component

    def render_line(self, y: int) -> Strip:
        # Bake offsets onto the strip the base class already produced (order
        # vs. the base's own `apply_style` doesn't matter — `Style.__add__`
        # unions `meta` regardless of which side offsets are applied from).
        strip = super().render_line(y)
        scroll_x, scroll_y = self.scroll_offset
        return strip.apply_offsets(scroll_x, scroll_y + y)

    def selection_updated(self, selection: Selection | None) -> None:
        # Re-run render_line so the highlight tracks the drag (the with-selection
        # path above bypasses the strip cache, so no cache clear is needed).
        self.refresh()

    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        text = "\n".join(strip.text for strip in self.lines)
        return selection.extract(text), "\n"


class LogPane(Widget):
    """The side column's log panel: follows the focused row, and `l` expands it
    to full view. The source, stream state and filter show on the panel border."""

    def __init__(self, default_options: LogOptions | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._container_id: str = ""
        self._container_name: str = ""
        self._following = False
        self._paused = False
        self._generation: int = 0
        self._log_stream: LogSource | None = None
        self._expanded = False
        self._stream_factory: Callable[[str, LogOptions], LogSource] | None = None
        # Lines, filter, timestamps toggle and match navigation live in core.
        self._buffer = LogBuffer()
        # Lines the pump thread has queued since the last UI-thread drain.
        # Swapped out for a fresh list under `_pending_lock` on each drain —
        # the pump thread only ever appends, so the lock's critical sections
        # stay tiny. Nothing drains while the app is suspended (exec shell),
        # so it is bounded like the buffer: older lines would be evicted anyway.
        self._pending = self._new_pending()
        self._pending_lock = threading.Lock()
        self._drain_timer: Timer | None = None
        # Cached at mount so the pump-thread drain (and every other hot-path
        # write) skips a `query_one` per call.
        self._log_view: SelectableRichLog | None = None
        self._filter_timer: Timer | None = None
        self._options = default_options or LogOptions()
        self._wrap = False

    def _new_pending(self) -> deque[LogLine]:
        return deque(maxlen=self._buffer.lines.maxlen)

    def compose(self) -> ComposeResult:
        yield Input(placeholder="Filter logs... (Esc to clear)", id=LOG_PANE_SEARCH_ID)
        yield SelectableRichLog(
            id=LOG_PANE_VIEW_ID,
            markup=True,
            highlight=False,
            max_lines=self._buffer.lines.maxlen,
        )

    def on_mount(self) -> None:
        self.query_one(f"#{LOG_PANE_SEARCH_ID}", Input).display = False
        self._log_view = self.query_one(f"#{LOG_PANE_VIEW_ID}", SelectableRichLog)
        self._update_header()

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self._update_header()

    def focus_view(self) -> None:
        """Give the log view keyboard focus (so `/` filters the logs)."""
        self._view.focus()

    def unload(self) -> None:
        """Stop following and empty the panel (the focus left what it showed)."""
        self.stop_follow()
        self._container_id = ""
        self._container_name = ""
        self._stream_factory = None
        self._buffer.reset(keep_filter=False)
        search_bar = self.query_one(f"#{LOG_PANE_SEARCH_ID}", Input)
        search_bar.value = ""
        search_bar.display = False
        self._view.clear()
        self._update_header()

    @property
    def log_title(self) -> str:
        """Human-readable name of the current source (for the export filename)."""
        return self._container_name

    @property
    def _view(self) -> SelectableRichLog:
        """The log `RichLog`, cached at mount — avoids a `query_one` on every
        drained batch (the hot path a chatty stream exercises repeatedly)."""
        if self._log_view is None:
            self._log_view = self.query_one(f"#{LOG_PANE_VIEW_ID}", SelectableRichLog)
        return self._log_view

    def load(
        self,
        container_id: str,
        container_name: str,
        stream_factory: Callable[[str, LogOptions], LogSource],
    ) -> None:
        self.stop_follow()
        self._container_id = container_id
        self._container_name = container_name
        self._stream_factory = stream_factory
        self._buffer.reset(keep_filter=False)
        search_bar = self.query_one(f"#{LOG_PANE_SEARCH_ID}", Input)
        search_bar.value = ""
        search_bar.display = False
        self._view.clear()
        self._start_follow()
        self._update_header()

    def _update_header(self) -> None:
        """Title: `logs · web · following`; subtitle: the keys that apply."""
        if not self._container_name:
            title = "logs"
        else:
            if self._following and self._paused:
                state = "[b]paused[/]"
            elif self._following:
                state = "following"
            else:
                state = "[dim]ended[/]"
            title = (
                f"logs · {escape(self._container_name)} · {state}"
                f"{self._buffer.filter_hint()}"
            )
        self.border_title = Text.from_markup(title)
        self.border_subtitle = (
            "l back · f follow · / search"
            if self._expanded
            else "l full view · f follow · / search"
        )

    def toggle_follow(self) -> None:
        if self._following:
            was_paused = self._paused
            self._paused = not self._paused
            if was_paused and not self._paused:
                self._render_to_view()
        else:
            self._start_follow()
        self._update_header()

    def clear_log(self) -> None:
        self._buffer.clear()
        self._view.clear()
        self._update_header()

    def toggle_search(self) -> None:
        search_bar = self.query_one(f"#{LOG_PANE_SEARCH_ID}", Input)
        if search_bar.display:
            self._close_search()
        else:
            search_bar.display = True
            search_bar.focus()

    def _close_search(self) -> None:
        search_bar = self.query_one(f"#{LOG_PANE_SEARCH_ID}", Input)
        search_bar.display = False
        search_bar.value = ""
        self._buffer.set_filter("")
        self._render_to_view()
        self._update_header()

    @on(Input.Changed, f"#{LOG_PANE_SEARCH_ID}")
    def _on_filter_changed(self, event: Input.Changed) -> None:
        self._buffer.set_filter(event.value)
        if self._filter_timer is not None:
            self._filter_timer.stop()
        self._filter_timer = self.set_timer(0.2, self._render_to_view)

    @on(Input.Submitted, f"#{LOG_PANE_SEARCH_ID}")
    def _on_filter_submitted(self, event: Input.Submitted) -> None:
        self._view.focus()

    def on_key(self, event) -> None:
        search_bar = self.query_one(f"#{LOG_PANE_SEARCH_ID}", Input)
        if event.key == "slash" and not search_bar.display:
            event.stop()
            self.toggle_search()
        elif event.key == "escape" and search_bar.display:
            event.stop()
            self._close_search()

    def _render_to_view(self) -> None:
        log_view = self._view
        log_view.clear()
        for markup in self._buffer.render_all():
            log_view.write(markup)
        self._fit_matches()
        self._update_header()

    def _ingest_batch(self, batch: Iterable[LogLine]) -> None:
        """Apply one drained batch: store every line, render only if not
        paused — one pass per batch instead of one `call_from_thread` hop
        per line."""
        for markup in self._buffer.ingest(batch, render=not self._paused):
            self._view.write(markup)
        self._fit_matches()

    def _fit_matches(self) -> None:
        """Stop counting matches the view has trimmed. Nothing is recorded
        while writes wait for the view's size, so there is nothing to fit."""
        if self._view.line_starts:
            self._buffer.fit_view(len(self._view.line_starts))

    def toggle_timestamps(self) -> None:
        self._buffer.toggle_timestamps()
        self._render_to_view()

    def toggle_wrap(self) -> None:
        self._wrap = not self._wrap
        # Set before re-rendering: RichLog decides wrapping as each line is
        # written, and _render_to_view rewrites the whole buffer.
        self._view.wrap = self._wrap
        self._render_to_view()

    def jump(self, delta: int) -> None:
        """Move the search cursor to the next/prev match and scroll to it.

        Only meaningful while a filter is active (every visible line is then a
        match). Wraps around the ends like a pager."""
        # Writes deferred until the view had a size may have trimmed since.
        self._fit_matches()
        if self._buffer.jump(delta) is None:
            return
        view = self._view
        row = self._buffer.match_row(view.line_starts, view.trimmed_rows)
        self._view.scroll_to(y=row, animate=False)
        self._update_header()

    def jump_home(self) -> None:
        self._view.scroll_home(animate=False)

    def jump_end(self) -> None:
        self._view.scroll_end(animate=False)

    def export_text(self) -> str:
        """The full buffer as plain text (timestamps + stderr markers)."""
        return self._buffer.export_text()

    def set_options(self, options: LogOptions) -> None:
        """Apply new tail/since options — re-subscribes the stream from scratch."""
        self._options = options
        self.stop_follow()
        self._buffer.reset(keep_filter=True)
        self._view.clear()
        self._start_follow()
        self._update_header()

    @property
    def options(self) -> LogOptions:
        return self._options

    def _start_follow(self) -> None:
        if not self._stream_factory:
            return
        with self._pending_lock:
            self._generation += 1
            generation = self._generation
            self._pending = self._new_pending()
        log_stream = self._stream_factory(self._container_id, self._options)
        self._log_stream = log_stream
        self._following = True
        self._paused = False
        threading.Thread(
            target=self._stream_logs, args=(generation, log_stream), daemon=True
        ).start()
        self._drain_timer = self.set_interval(
            _DRAIN_INTERVAL_SECONDS, self._drain_pending
        )

    def _stream_logs(self, generation: int, log_stream: LogSource) -> None:
        """Pump thread: only ever appends to `_pending` — no UI-thread hop per
        line. `_drain_pending` (a UI-side timer) and `_on_stream_ended` (below)
        are the sole consumers, both running on the UI thread."""
        for line in log_stream:
            # Checked under the lock so a reload can't slip in before the append.
            with self._pending_lock:
                if not self._following or self._generation != generation:
                    break
                self._pending.append(line)
        if self._generation == generation:
            try:
                self.app.call_from_thread(self._on_stream_ended, generation)
            except Exception:
                pass

    def _drain_pending(self) -> None:
        """UI-thread timer callback: flush whatever the pump thread queued
        since the last tick, in one pass."""
        with self._pending_lock:
            if not self._pending:
                return
            batch = self._pending
            self._pending = self._new_pending()
        self._ingest_batch(batch)
        self._update_header()

    def _on_stream_ended(self, generation: int) -> None:
        """The stream is done (or was superseded) — flush any residual lines
        before reflecting "stream ended" in the header, so nothing queued
        right before the end is silently dropped. Also stops the drain timer:
        `_start_follow`/`stop_follow` are the only other places that would
        otherwise stop it, so a naturally-finished stream would leave it
        ticking at 20Hz for no reason until the pane is reloaded or closed.

        A newer stream may have started while this call was queued, so it
        only applies to the generation that ended."""
        if generation != self._generation:
            return
        self._following = False
        if self._drain_timer is not None:
            self._drain_timer.stop()
            self._drain_timer = None
        self._drain_pending()
        self._update_header()

    def stop_follow(self) -> None:
        self._following = False
        self._paused = False
        if self._drain_timer is not None:
            self._drain_timer.stop()
            self._drain_timer = None
        if self._log_stream is not None:
            self._log_stream.stop()
            self._log_stream = None
        self._drain_pending()

    def on_unmount(self) -> None:
        self.stop_follow()


class LogOptionsScreen(ModalScreen):
    """Pick log tail depth and `--since` window; dismisses with a `LogOptions`.

    Display-only picker (same convention as the other modals): it takes the
    current `LogOptions`, pre-selects the matching choices, and hands back a new
    `LogOptions` on OK (or `None` on Cancel/Escape). The caller re-subscribes
    the stream. Timestamps/wrap are instant view toggles, so they stay as their
    own keys rather than living here.
    """

    _TAIL_CHOICES = (
        ("100 lines", "100"),
        ("500 lines", "500"),
        ("5000 lines", "5000"),
        ("All", "all"),
    )
    _SINCE_CHOICES = (
        ("Off", "0"),
        ("Last 5 min", "300"),
        ("Last 15 min", "900"),
        ("Last hour", "3600"),
        ("Last 6 hours", "21600"),
    )

    def __init__(self, options: LogOptions) -> None:
        super().__init__()
        self._options = options

    def compose(self) -> ComposeResult:
        tail_val = "all" if self._options.tail is None else str(self._options.tail)
        with Vertical():
            yield Label("[b]Log options[/b]", id="log-options-title")
            yield Label("Tail (lines to load)")
            yield Select(
                self._TAIL_CHOICES,
                value=tail_val,
                allow_blank=False,
                id=LOG_OPTIONS_TAIL_ID,
            )
            yield Label("Since (time window)")
            yield Select(
                self._SINCE_CHOICES,
                value=str(self._options.since_seconds),
                allow_blank=False,
                id=LOG_OPTIONS_SINCE_ID,
            )
            with Horizontal():
                yield Button("OK", variant="primary", id=BTN_LOG_OPTIONS_OK_ID)
                yield Button("Cancel", id=BTN_LOG_OPTIONS_CANCEL_ID)

    def on_key(self, event) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)

    @on(Button.Pressed, f"#{BTN_LOG_OPTIONS_OK_ID}")
    def _ok(self) -> None:
        tail_raw = self.query_one(f"#{LOG_OPTIONS_TAIL_ID}", Select).value
        since_raw = self.query_one(f"#{LOG_OPTIONS_SINCE_ID}", Select).value
        tail = None if tail_raw == "all" else int(str(tail_raw))
        self.dismiss(LogOptions(tail=tail, since_seconds=int(str(since_raw))))

    @on(Button.Pressed, f"#{BTN_LOG_OPTIONS_CANCEL_ID}")
    def _cancel(self) -> None:
        self.dismiss(None)

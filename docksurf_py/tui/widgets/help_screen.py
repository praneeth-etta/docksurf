"""HelpScreen — the `?` keybindings sheet: the active tab's keys first, a filter
box, destructive keys in red, laid out over up to three columns.

Display and input only. The rows are reflected from the live `BINDINGS` by the
app (so the sheet can't drift from what is bound); ordering, filtering, merging
and markup come from `core.render.help`.
"""

from collections.abc import Sequence

from rich.markup import escape
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Key, Resize
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from docksurf_py.core.render.help import (
    HelpRow,
    balance_columns,
    column_markups,
    layout_sections,
    legend_markup,
)
from docksurf_py.core.render.palette import Palette
from docksurf_py.core.types import TabID

_MAX_COLUMNS = 3
# Inner width needed for 3 and for 2 columns before the sheet drops to fewer.
_THREE_COLUMNS_FROM = 110
_TWO_COLUMNS_FROM = 70
_COLUMN_GAP = 4


class HelpScreen(ModalScreen):
    """Keybindings cheat sheet. `active` is the tab whose keys lead; `first`
    names a section (the Prune screen's) that leads instead."""

    def __init__(
        self,
        rows: Sequence[HelpRow],
        palette: Palette,
        active: TabID | None = None,
        first: str = "",
    ) -> None:
        super().__init__()
        self._rows = rows
        self._palette = palette
        self._active = active
        self._first = first
        self._query = ""

    def compose(self) -> ComposeResult:
        with Vertical(id="help-modal", classes="panel"):
            with Horizontal(id="help-top"):
                yield Static(Text.from_markup(f"[bold {self._palette.primary}]/[/]"))
                yield Input(
                    placeholder='type to filter, e.g. "log" or "delete"…',
                    id="help-filter",
                )
                yield Static(
                    Text.from_markup(legend_markup(self._palette)), id="help-legend"
                )
            with VerticalScroll(id="help-scroll"):
                with Horizontal(id="help-cols"):
                    for i in range(_MAX_COLUMNS):
                        yield Static(classes="help-col", id=f"help-col-{i}")

    def on_mount(self) -> None:
        modal = self.query_one("#help-modal")
        modal.border_title = (
            "keys · this screen first" if self._first else "keys · current tab first"
        )
        modal.border_subtitle = "esc or ? to close"
        self.query_one("#help-scroll").focus()
        self.call_after_refresh(self._repaint)

    def on_resize(self, event: Resize) -> None:
        self.call_after_refresh(self._repaint)

    def _column_count(self, width: int) -> int:
        if width >= _THREE_COLUMNS_FROM:
            return 3
        return 2 if width >= _TWO_COLUMNS_FROM else 1

    def _repaint(self) -> None:
        width = self.query_one("#help-scroll").size.width
        if width <= 0:
            return
        count = self._column_count(width)
        sections = layout_sections(self._rows, self._active, self._query, self._first)
        if not sections:
            blocks = [
                Text.from_markup(
                    f"[{self._palette.muted}]No keys match “{escape(self._query)}”[/]"
                )
            ]
        else:
            columns = balance_columns(sections, count)
            rule = max((width - 2) // len(columns) - _COLUMN_GAP - 1, 10)
            blocks = [
                Text.from_markup(m)
                for m in column_markups(columns, self._palette, rule)
            ]
        tallest = (
            max((sum(s.height for s in col) for col in columns), default=1)
            if sections
            else 1
        )
        # Chrome: border, padding, the filter row and its gap.
        self.query_one("#help-modal").styles.height = tallest + 7
        for i in range(_MAX_COLUMNS):
            column = self.query_one(f"#help-col-{i}", Static)
            column.display = i < len(blocks)
            if i < len(blocks):
                column.update(blocks[i])

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self._query = event.value
        self._repaint()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.query_one("#help-scroll").focus()

    def on_key(self, event: Key) -> None:
        filter_box = self.query_one("#help-filter", Input)
        if event.key == "escape":
            # Stop the event — otherwise it bubbles to the app's global bindings
            # after dismiss().
            event.stop()
            if filter_box.value:
                filter_box.value = ""
                self.query_one("#help-scroll").focus()
            else:
                self.dismiss()
        elif event.key == "question_mark" and not filter_box.has_focus:
            event.stop()
            self.dismiss()
        elif event.key == "slash" and not filter_box.has_focus:
            event.stop()
            filter_box.focus()

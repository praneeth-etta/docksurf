"""ProgressScreen — the scrolling status log behind pull and rebuild."""

from rich.markup import escape
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, RichLog


class ProgressScreen(ModalScreen):
    """Display-only: the controller streams on a background worker and calls
    `append(line)` per line via `call_from_thread`. Escape or Close dismisses;
    a write after dismiss fails and stops the pump.
    """

    TITLE_ID: str
    VIEW_ID: str
    BUTTON_ID: str

    def __init__(self, title: str) -> None:
        super().__init__()
        self._title = title
        # A line can arrive (via call_from_thread) before this modal finishes
        # mounting: buffer and flush on_mount instead of letting a bare
        # query_one raise and kill the pump.
        self._pending_lines: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(f"[b]{escape(self._title)}[/b]", id=self.TITLE_ID)
            yield RichLog(id=self.VIEW_ID, markup=True, highlight=False)
            yield Button("Close", variant="primary", id=self.BUTTON_ID)

    def on_mount(self) -> None:
        if not self._pending_lines:
            return
        log = self.query_one(f"#{self.VIEW_ID}", RichLog)
        for line in self._pending_lines:
            log.write(line)
        self._pending_lines.clear()

    def append(self, line: str) -> None:
        if not self.is_mounted:
            self._pending_lines.append(line)
            return
        self.query_one(f"#{self.VIEW_ID}", RichLog).write(line)

    def on_key(self, event) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss()

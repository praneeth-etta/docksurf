"""WhaleScreen — a fun/polish easter egg: an animated ASCII whale breaching."""

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from docksurf_py.core.render.palette import Palette
from docksurf_py.core.render.whale import whale_frames

_FRAME_SECONDS = 0.65


class WhaleScreen(ModalScreen):
    """`~`: a whale breaching in rolling waves. Pure fun/polish — no Docker
    I/O, nothing to configure. Dismisses on `Esc` or `~`. The frames are
    coloured from the active theme's `Palette` (`core/render/whale.py`)."""

    _frame_index: int = 0
    _timer = None

    def __init__(self, palette: Palette) -> None:
        super().__init__()
        self._frames = whale_frames(palette)

    def compose(self) -> ComposeResult:
        with Vertical() as box:
            box.border_title = "docksurf"
            box.border_subtitle = "esc close"
            yield Static(Text.from_markup(self._frames[0]), id="whale-canvas")

    def on_mount(self) -> None:
        self._timer = self.set_interval(_FRAME_SECONDS, self._advance)

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def _advance(self) -> None:
        self._frame_index = (self._frame_index + 1) % len(self._frames)
        self.query_one("#whale-canvas", Static).update(
            Text.from_markup(self._frames[self._frame_index])
        )

    def on_key(self, event) -> None:
        # Textual names the `~` key "tilde"; `"~"` alone never matched.
        if event.key in ("escape", "tilde"):
            event.stop()
            self.dismiss()

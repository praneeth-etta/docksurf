"""DataTable subclasses, one per tab. Keys are bound on `DockSurfApp.BINDINGS`,
which fire whatever has focus; each action checks its own tab."""

from rich.style import Style
from textual.widgets import DataTable


class ResourceTable(DataTable):
    """Base for the four resource tables: whole-row background tints and the
    cursor-gutter bookkeeping. Display state only; which rows are headers or
    marked is decided by the caller (`TableRenderer`) from core state."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # Row index -> extra style (group header surface, marked background).
        self.row_tints: dict[int, Style] = {}
        # Row currently showing the `▌` cursor gutter, if any.
        self.gutter_row: int | None = None

    def clear(self, columns: bool = False):
        self.row_tints = {}
        self.gutter_row = None
        return super().clear(columns=columns)

    def set_row_tint(self, row: int, style: Style | None) -> None:
        if style is None:
            self.row_tints.pop(row, None)
        else:
            self.row_tints[row] = style
        self.refresh()

    # Private Textual hook (8.2.7): tints every segment of a row, padding
    # between cells included. `tests/test_tui_helpers.py` fails if a
    # Textual upgrade removes or renames it.
    def _get_row_style(self, row_index: int, base_style: Style) -> Style:
        style = super()._get_row_style(row_index, base_style)
        tint = self.row_tints.get(row_index)
        return style + tint if tint is not None else style


class ContainerTable(ResourceTable):
    """The Containers table."""

    def __init__(self, *args, **kwargs) -> None:
        # DataTable's default ("css") makes the cursor row's CSS foreground
        # color override every cell's own color, including the status dot
        # prefixed to the Name cell, which would otherwise go flat/unreadable
        # on exactly the row a user is currently looking at.
        kwargs.setdefault("cursor_foreground_priority", "renderable")
        super().__init__(*args, **kwargs)


class ImageTable(ResourceTable):
    """The Images table."""


class VolumeTable(ResourceTable):
    """The Volumes table."""


class NetworkTable(ResourceTable):
    """The Networks table."""

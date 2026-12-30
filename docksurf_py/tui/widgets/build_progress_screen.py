"""BuildProgressScreen — live `docker compose up --build` progress log."""

from docksurf_py.tui.ids import BTN_BUILD_PROGRESS_CLOSE_ID, BUILD_PROGRESS_VIEW_ID
from docksurf_py.tui.widgets.progress_screen import ProgressScreen


class BuildProgressScreen(ProgressScreen):
    """Live rebuild progress. The controller dismisses it itself on success
    and leaves it up on failure so the error can be read."""

    TITLE_ID = "build-progress-title"
    VIEW_ID = BUILD_PROGRESS_VIEW_ID
    BUTTON_ID = BTN_BUILD_PROGRESS_CLOSE_ID

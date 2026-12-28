"""PullProgressScreen — live `docker pull` progress log."""

from docksurf_py.tui.ids import BTN_PULL_PROGRESS_CLOSE_ID, PULL_PROGRESS_VIEW_ID
from docksurf_py.tui.widgets.progress_screen import ProgressScreen


class PullProgressScreen(ProgressScreen):
    """Live `docker pull` progress."""

    TITLE_ID = "pull-progress-title"
    VIEW_ID = PULL_PROGRESS_VIEW_ID
    BUTTON_ID = BTN_PULL_PROGRESS_CLOSE_ID

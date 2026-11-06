from enum import StrEnum

from docksurf_py.core.types import SafeMarkup, TabID


# Table IDs
class TableID(StrEnum):
    CONTAINERS = "table-containers"
    IMAGES = "table-images"
    VOLUMES = "table-volumes"
    NETWORKS = "table-networks"


# Generic widget IDs
LOG_PANE_ID = "log-pane"
LOG_PANE_VIEW_ID = "log-pane-view"
LOG_PANE_SEARCH_ID = "log-pane-search"

# LogOptionsScreen widget IDs
LOG_OPTIONS_TAIL_ID = "log-options-tail"
LOG_OPTIONS_SINCE_ID = "log-options-since"
BTN_LOG_OPTIONS_OK_ID = "log-options-ok"
BTN_LOG_OPTIONS_CANCEL_ID = "log-options-cancel"

# InspectScreen widget IDs
INSPECT_VIEW_ID = "inspect-view"
INSPECT_SEARCH_ID = "inspect-search"
BTN_INSPECT_CLOSE_ID = "inspect-close"

# PullProgressScreen widget IDs
PULL_PROGRESS_VIEW_ID = "pull-progress-view"
BTN_PULL_PROGRESS_CLOSE_ID = "pull-progress-close"

# BuildProgressScreen widget IDs
BUILD_PROGRESS_VIEW_ID = "build-progress-view"
BTN_BUILD_PROGRESS_CLOSE_ID = "build-progress-close"

# LayerHistoryScreen widget IDs
BTN_LAYER_HISTORY_CLOSE_ID = "layer-history-close"

# ContainerPickerScreen widget IDs
PICKER_LIST_ID = "picker-list"
BTN_PICKER_CANCEL_ID = "picker-cancel"

# PruneScreen widget IDs
PRUNE_TOP_ID = "prune-top"
PRUNE_BOTTOM_ID = "prune-bottom"
PRUNE_DISK_ID = "prune-disk"
PRUNE_MAIN_ID = "prune-main"
PRUNE_TARGETS_PANEL_ID = "prune-targets-panel"
PRUNE_TARGETS_ID = "prune-targets"
PRUNE_LEGEND_ID = "prune-legend"
PRUNE_TARGETS_HINT_ID = "prune-targets-hint"
PRUNE_PREVIEW_PANEL_ID = "prune-preview-panel"
PRUNE_AGE_ID = "prune-age"
PRUNE_BANNER_ID = "prune-banner"
PRUNE_PREVIEW_ID = "prune-preview"
PRUNE_PREVIEW_HINT_ID = "prune-preview-hint"
PRUNE_STRIP_ID = "prune-strip"

DETAIL_PANE_ID = "detail-pane"
LIVE_PANEL_ID = "live-panel"
LAYERS_PANEL_ID = "layers-panel"
SAFE_DELETE_PANEL_ID = "safe-delete-panel"
DISK_PANEL_ID = "disk-panel"
TOPOLOGY_PANEL_ID = "topology-panel"
ENDPOINTS_PANEL_ID = "endpoints-panel"
SEARCH_BAR_ID = "search-bar"
TOP_BAR_ID = "top-bar"
BOTTOM_BAR_ID = "bottom-bar"
CHIP_BAR_ID = "chip-bar"
LIST_PANEL_ID = "list-panel"
LIST_TOOLBAR_ID = "list-toolbar"
TOOLBAR_LINE_ID = "toolbar-line"
SIDE_COLUMN_ID = "side-column"
MAIN_CONTAINER_ID = "main-container"
REFRESH_LOADING_ID = "refresh-loading"

# Confirm-dialog button IDs
BTN_CONFIRM_ID = "confirm"
BTN_CANCEL_ID = "cancel"
CONFIRM_FORCE_CHECKBOX_ID = "confirm-force"

# Empty-state placeholder IDs — one per resource table, shown instead of the
# table itself whenever it has zero rows (see TableRenderer._update_empty_state).
EMPTY_STATE_IDS: dict[TabID, str] = {
    TabID.CONTAINERS: "empty-containers",
    TabID.IMAGES: "empty-images",
    TabID.VOLUMES: "empty-volumes",
    TabID.NETWORKS: "empty-networks",
}

# Shown when a tab's table is genuinely empty (no active search, Docker
# connected) — a nudge toward the command that would populate it.
EMPTY_STATE_HINTS: dict[TabID, str] = {
    TabID.CONTAINERS: "No containers — try `docker run hello-world`",
    TabID.IMAGES: "No images — try `docker pull nginx`",
    TabID.VOLUMES: "No volumes — try `docker volume create my-volume`",
    TabID.NETWORKS: "No networks — try `docker network create my-network`",
}

# Persistent "Docker unreachable" banner, docked under the top bar for as long
# as the connection stays down (the top bar's `○ offline`, the bottom bar's
# message and a toast also exist, but the toast expires after 12s — see
# SnapshotManager._maybe_notify_connection_change).
CONNECTION_BANNER_ID = "connection-banner"

# Filter-input placeholder per tab (the one shared query applies to every tab).
FILTER_PLACEHOLDERS: dict[TabID, str] = {
    TabID.CONTAINERS: "/ filter by name, image or project…",
    TabID.IMAGES: "/ filter by repository or tag…",
    TabID.VOLUMES: "/ filter by name, driver or mountpoint…",
    TabID.NETWORKS: "/ filter by name, driver or subnet…",
}

# PromptScreen button IDs
BTN_PROMPT_OK_ID = "prompt-ok"
BTN_PROMPT_CANCEL_ID = "prompt-cancel"


# Multi-select mark glyph — the leading-column cell for a marked row. Shared
# between renderer.py (row population) and actions.py (single-cell update on
# toggle) so both draw the same glyph without one importing the other.
MARK_GLYPH = SafeMarkup("[bold cyan]●[/]")

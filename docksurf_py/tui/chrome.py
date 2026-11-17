"""
chrome.py — repaints the app frame (top bar, bottom bar, list panel title,
filter placeholder) from current state. ChromeController is a mixin composed
into DockSurfApp; the text itself comes from `core.render.chrome`.
"""

from typing import TYPE_CHECKING

from rich.text import Text
from textual.geometry import Size
from textual.widgets import TabbedContent

from docksurf_py.core.models import ComposeProject, Container, Image, Network, Volume
from docksurf_py.core.render.chrome import (
    GLOBAL_HINTS,
    HintContext,
    RowKind,
    bottom_bar,
    chip_bar,
    compact_list_title,
    global_counts,
    key_hints,
    list_title,
    tab_summaries,
    top_bar,
)
from docksurf_py.core.render.images import (
    Reclaim,
    images_footer,
    marked_reclaim,
    reclaim_note,
)
from docksurf_py.core.render.networks import networks_footer
from docksurf_py.core.render.observability import images_disk_line, render_df_bars
from docksurf_py.core.render.palette import fg
from docksurf_py.core.render.volumes import (
    known_sizes,
    volumes_footer,
    volumes_toolbar_line,
)
from docksurf_py.core.state.navigation import related_containers
from docksurf_py.core.state.status import RunState, classify, partition_counts
from docksurf_py.core.state.tables import RowGroup
from docksurf_py.core.state.view import LayoutMode
from docksurf_py.core.types import SafeMarkup, TabID
from docksurf_py.tui.ids import (
    BOTTOM_BAR_ID,
    CHIP_BAR_ID,
    DISK_PANEL_ID,
    FILTER_PLACEHOLDERS,
    LIST_PANEL_ID,
    SEARCH_BAR_ID,
    TOOLBAR_LINE_ID,
    TOP_BAR_ID,
)
from docksurf_py.tui.widgets import (
    BottomBar,
    ChipBar,
    DiskPanel,
    SearchBar,
    ToolbarLine,
    TopBar,
)

if TYPE_CHECKING:
    from docksurf_py.tui.app import AppContext

    _Base = AppContext
else:
    # Real runtime base is `object` — see app.py's `AppContext` docstring.
    _Base = object


class ChromeController(_Base):
    """Keeps the frame in step with the snapshot, cursor, tab, marks,
    connection and theme. Every method is cheap and safe to call redundantly."""

    def _repaint_chrome(self) -> None:
        """Repaint everything the frame shows. No-ops while the app is not
        fully mounted or is shutting down (a queued event can outlive the
        widgets)."""
        if not self.is_running:
            return
        self._repaint_top_bar()
        self._repaint_bottom_bar()
        self._repaint_list_panel()
        self._repaint_disk_panel()

    def _apply_layout(self, size: Size | None = None) -> None:
        """Adopt the layout for a terminal size (default: the current one).
        Runs on mount and on every resize; does nothing unless the mode flips.
        A Resize handler passes the event's size, since `self.size` can still
        be the old one then. The class goes on the app, not `self.screen`,
        which may be a modal."""
        size = size or self.size
        if not self._view.resize(size.width, size.height):
            return
        self.set_class(self._view.layout is LayoutMode.COMPACT, "-compact")
        if not self.is_running:
            return
        self._rebuild_columns()
        self._sync_filter_row()
        self._sync_log_layout()
        self._retarget_side()  # stops or starts the streams only the side shows
        self._repaint_chrome()

    def action_toggle_side(self) -> None:
        """`z`: hide or show the side column, so the list takes the full width.
        The streams that only the side column shows stop while it is hidden."""
        if self._view.logs_full:
            return  # full-view logs fill the screen; `l` or Esc leaves them
        self._view.toggle_side()
        self._sync_log_layout()
        self._retarget_side()
        self._repaint_chrome()
        if self._view.layout is LayoutMode.COMPACT and not self._view.side_overlay:
            # Back to the list: the table lost focus when it was hidden.
            active = self.query_one(TabbedContent).active
            entry = self._resource_registry[TabID(active)]
            self.query_one(f"#{entry.table_id}").focus()

    def _sync_filter_row(self) -> None:
        """Compact hides the filter row to save a row; it comes back while the
        filter has focus or a query is active, so the filter is never invisible.
        (`-filtering` only matters to the stylesheet in compact mode.)"""
        if not self.is_running or not self.screen_stack:
            return  # a focus event dispatched during teardown
        # Focus also moves inside modals, where `query_one` would search the
        # modal; the filter lives on the base screen.
        bar = self.screen_stack[0].query_one(f"#{SEARCH_BAR_ID}", SearchBar)
        self.set_class(bar.has_focus or bool(bar.value), "-filtering")

    def _repaint_top_bar(self) -> None:
        if not self.is_running:
            return
        active = TabID(self.query_one(TabbedContent).active)
        tabs = tab_summaries(self.snapshot)
        view = self._view
        theme_label = self.theme.removeprefix("docksurf-")
        context = self.docker.connection.context if self.docker else ""
        compact = view.layout is LayoutMode.COMPACT
        palette = view.palette
        self.query_one(f"#{TOP_BAR_ID}", TopBar).set_builder(
            lambda width: top_bar(
                tabs,
                active,
                context,
                view.connection,
                theme_label,
                palette,
                compact=compact,
                width=width,
            )
        )

    def _repaint_bottom_bar(self) -> None:
        if not self.is_running:
            return
        ctx = self._hint_context()
        hints = key_hints(ctx)
        counts = global_counts(self.snapshot)
        view = self._view
        message = view.connection_message if view.connection == "offline" else ""
        palette = view.palette
        compact = view.layout is LayoutMode.COMPACT
        self.query_one(f"#{BOTTOM_BAR_ID}", BottomBar).set_builder(
            lambda width: bottom_bar(
                hints,
                counts,
                palette,
                width=width,
                message=message,
                global_hints=() if ctx.filtering else GLOBAL_HINTS,
                compact=compact,
            )
        )

    def _repaint_list_panel(self) -> None:
        """Panel title (`containers · 15 · grouped by project`) and the filter
        placeholder for the active tab."""
        if not self.is_running:
            return
        active = TabID(self.query_one(TabbedContent).active)
        entry = self._resource_registry[active]
        panel = self.query_one(f"#{LIST_PANEL_ID}")
        rows = self._tables.rows.get(active, [])
        shown = sum(
            1 for row in rows if not isinstance(row, (ComposeProject, RowGroup))
        )
        total = (
            len(entry.kind.snapshot_items(self.snapshot))
            if self.snapshot is not None
            else shown
        )
        if self._view.layout is LayoutMode.COMPACT:
            up = failed = None
            if active == TabID.CONTAINERS:
                shown_containers = [r for r in rows if isinstance(r, Container)]
                up, _down, failed = partition_counts(shown_containers)
            panel.border_title = compact_list_title(active, shown, up, failed or 0)
        else:
            panel.border_title = list_title(
                active,
                shown,
                self._tables.sort(active),
                grouped=entry.kind.groups_by_project or entry.kind.grouped_by,
                total=total,
            )
        search_bar = self.query_one(f"#{SEARCH_BAR_ID}", SearchBar)
        search_bar.placeholder = FILTER_PLACEHOLDERS[active]
        self._repaint_chip_bar(active, search_bar.value)
        self._repaint_toolbar_line()
        self._repaint_footer()

    def _repaint_footer(self) -> None:
        """The list panel's bottom line (marked summary, notes), if the active
        tab has one."""
        if not self.is_running:
            return
        active = TabID(self.query_one(TabbedContent).active)
        build = self._resource_registry[active].footer
        panel = self.query_one(f"#{LIST_PANEL_ID}")
        marked = self._marked_items(active)
        if self._view.layout is LayoutMode.COMPACT:
            # Room for one short note: the marked summary, else how to see more.
            if build is not None and marked:
                panel.border_subtitle = Text.from_markup(build(marked))
            else:
                panel.border_subtitle = Text.from_markup(
                    f"{fg(self._view.palette, 'strong', 'z')} "
                    f"{fg(self._view.palette, 'muted', 'detail')}"
                )
            return
        if build is None:
            panel.border_subtitle = ""
            return
        panel.border_subtitle = Text.from_markup(build(marked))

    def _marked_image_reclaim(self, marked: list[Image]) -> Reclaim | None:
        images = self.snapshot.images if self.snapshot is not None else []
        return marked_reclaim(marked, images, self._details.image_shared_sizes())

    def _images_footer(self, marked: list[Image]) -> SafeMarkup:
        return images_footer(
            marked, self._marked_image_reclaim(marked), self._view.palette
        )

    def _images_delete_note(self, items: list[Image]) -> str:
        """The confirm dialog's `Frees 412MB.` for removing `items`."""
        return reclaim_note(self._marked_image_reclaim(items))

    def _repaint_toolbar_line(self) -> None:
        """The active tab's summary line above the filter, hidden if it has none."""
        if not self.is_running:
            return
        active = TabID(self.query_one(TabbedContent).active)
        build = self._resource_registry[active].toolbar_line
        line = self.query_one(f"#{TOOLBAR_LINE_ID}", ToolbarLine)
        # The summary line is wide-only: 80x24 has no spare row for it.
        line.display = (
            build is not None
            and self.snapshot is not None
            and self._view.layout is not LayoutMode.COMPACT
        )
        if build is not None:
            line.set_builder(build)

    def _images_toolbar_line(self, width: int) -> SafeMarkup:
        images = self.snapshot.images if self.snapshot is not None else []
        return images_disk_line(
            self._details.system_df, images, width, self._view.palette
        )

    def _repaint_disk_panel(self) -> None:
        """The Volumes tab's disk bars from the cached `docker system df`, or a
        placeholder until the first fetch lands."""
        if not self.is_running:
            return
        panel = self.query_one(f"#{DISK_PANEL_ID}", DiskPanel)
        df = self._details.system_df
        p = self._view.palette
        if df is None:
            panel.show_message(fg(p, "muted", "· · ·  computing (w to refresh)"))
        else:
            panel.show_disk(lambda width: render_df_bars(df, p, width))

    def _volumes_footer(self, marked: list[Volume]) -> SafeMarkup:
        return volumes_footer(self._view.palette)

    def _networks_footer(self, marked: list[Network]) -> SafeMarkup:
        return networks_footer(self._view.palette)

    def _volumes_toolbar_line(self, width: int) -> SafeMarkup:
        volumes = self.snapshot.volumes if self.snapshot is not None else []
        known = len(known_sizes(volumes, self._details.volume_sizes))
        return volumes_toolbar_line(known, len(volumes), width, self._view.palette)

    def _repaint_chip_bar(self, active: TabID, query: str) -> None:
        chips = self._resource_registry[active].kind.chips
        markup = ""
        if chips and self.snapshot is not None:
            counts = self._tables.chip_counts(active, self.snapshot, query)
            markup = chip_bar(
                chips, counts, self._tables.active_chip[active], self._view.palette
            )
        self.query_one(f"#{CHIP_BAR_ID}", ChipBar).set_markup(markup)

    def _hint_context(self) -> HintContext:
        active = TabID(self.query_one(TabbedContent).active)
        item = self._get_focused_resource(active)
        row: RowKind = "none"
        compose = False
        if isinstance(item, ComposeProject):
            row = "project"
        elif isinstance(item, Container):
            running = classify(item) not in (RunState.STOPPED, RunState.FAILED)
            row = "container_running" if running else "container_stopped"
            compose = item.is_compose
        elif isinstance(item, Image):
            row = "image"
        elif isinstance(item, Volume):
            row = "volume"
        elif isinstance(item, Network):
            row = "network"
        elif isinstance(item, RowGroup):
            row = "volume_group" if active == TabID.VOLUMES else "network_group"
        return HintContext(
            tab=active,
            row=row,
            logs_full=self._view.logs_full,
            has_marks=self._tables.has_marks(active),
            compose=compose,
            filtering=self.query_one(f"#{SEARCH_BAR_ID}", SearchBar).has_focus,
            side_overlay=self._view.side_overlay,
            related=isinstance(item, (Image, Volume, Network))
            and bool(related_containers(item, self.snapshot)),
        )

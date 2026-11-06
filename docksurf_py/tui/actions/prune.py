"""PruneHandler — opens the full-screen prune picker and runs what it selects."""

import logging
import time

from textual import work
from textual.widgets import TabbedContent

from docksurf_py.core.models import DockerSnapshot, SystemDf
from docksurf_py.core.render.help import PRUNE_ROWS, S_PRUNE
from docksurf_py.core.render.volumes import ORPHANED_KEY
from docksurf_py.core.state.ops import Refusal
from docksurf_py.core.state.prune import (
    BUILD_CACHE,
    CONTAINERS,
    DANGLING,
    NETWORKS,
    TARGETS,
    UNUSED_IMAGES,
    VOLUMES,
    Candidate,
    PrunePlan,
    PruneReport,
    PruneState,
    build_candidates,
    plan_prune,
    reclaimed_between,
    run_prune,
)
from docksurf_py.core.state.tables import RowGroup
from docksurf_py.core.types import TabID
from docksurf_py.tui.actions.common import _Base
from docksurf_py.tui.widgets import HelpScreen, PruneScreen
from docksurf_py.tui.widgets.prune_screen import AGAIN

logger = logging.getLogger(__name__)

# Inspect kinds (`row_key`'s first element) for the targets that can be inspected.
_INSPECT_KIND = {
    CONTAINERS: "container",
    DANGLING: "image",
    UNUSED_IMAGES: "image",
    NETWORKS: "network",
    VOLUMES: "volume",
}


class PruneHandler(_Base):
    """The `P` screen: what could go, what is ticked, then the run. The
    decisions live in `core.state.prune`; this mixin feeds the screen data (the
    snapshot at once, `docker system df` as it arrives) and runs the plan on a
    worker thread."""

    def _orphan_group_in_focus(self) -> bool:
        """The cursor is on the Volumes tab's ORPHANED header or one of its
        volumes: `P` then opens the picker on the volumes target."""
        if self.query_one(TabbedContent).active != TabID.VOLUMES:
            return False
        item = self._get_focused_resource(TabID.VOLUMES)
        if isinstance(item, RowGroup):
            return item.key == ORPHANED_KEY
        return bool(item is not None and not getattr(item, "used_by", True))

    def _prune_candidates(
        self, snapshot: DockerSnapshot, df: SystemDf | None
    ) -> dict[str, list[Candidate]]:
        return build_candidates(snapshot, self._details.volume_sizes, df)

    @work
    async def action_prune(self) -> None:
        if not self.snapshot:
            self.notify("Nothing loaded yet to prune", severity="warning")
            return
        initial = VOLUMES if self._orphan_group_in_focus() else TARGETS[0].key
        while True:
            result = await self._open_prune_screen(initial)
            if result != AGAIN:
                return
            initial = TARGETS[0].key

    async def _open_prune_screen(self, initial: str) -> str | None:
        snapshot = self.snapshot
        assert snapshot is not None
        df = self._details.system_df
        state = PruneState(
            self._prune_candidates(snapshot, df),
            pending=() if df is not None else (BUILD_CACHE,),
        )
        screen = PruneScreen(
            state,
            self._view.palette,
            context=self.docker.connection.context,
            live=self.docker.is_connected,
            confirm_on=self.config.confirm_prune,
            df=df,
            on_run=lambda st: self._start_prune(screen, st),
            on_inspect=self._inspect_candidate,
            on_help=self._prune_help,
            initial_target=initial,
        )
        self._load_prune_df(screen)
        return await self.push_screen_wait(screen)

    # --- Disk figures ---

    @work(thread=True)
    def _load_prune_df(self, screen: PruneScreen) -> None:
        df = self.docker.system_df()
        self.call_from_thread(self._apply_prune_df, screen, df)

    def _apply_prune_df(self, screen: PruneScreen, df: SystemDf) -> None:
        if screen not in self.screen_stack:
            return
        fresh = df if df.entries else None
        if fresh is None:
            self.notify("Could not compute disk usage", severity="warning")
        else:
            self._store_df(fresh)
        snapshot = self.snapshot
        if snapshot is not None:
            screen.update_data(
                self._prune_candidates(snapshot, fresh or self._details.system_df),
                (),
                fresh or self._details.system_df,
            )

    def _store_df(self, df: SystemDf) -> None:
        self._details.store_system_df(df, time.monotonic())
        self._details.set_volume_sizes(
            {**self._details.volume_sizes, **df.volume_sizes}
        )

    # --- Running ---

    def _start_prune(self, screen: PruneScreen, state: PruneState) -> None:
        plan = plan_prune(self.docker, state)
        if isinstance(plan, Refusal):
            screen.show_error(plan.message)
            return
        self._execute_prune(screen, plan)

    @work(thread=True)
    def _execute_prune(self, screen: PruneScreen, plan: PrunePlan) -> None:
        # A fresh reading, not the cached one: that may date from an earlier
        # `w`, and anything pulled or built since would shrink the figure.
        reading = self.docker.system_df()
        before = reading if reading.entries else None
        report = run_prune(
            plan,
            lambda i, n, label: self.call_from_thread(
                screen.show_progress, i, n, label
            ),
        )
        after = self.docker.system_df()
        report.actual_bytes = reclaimed_between(before, after)
        self.call_from_thread(self._finish_prune, screen, report, after)

    def _finish_prune(
        self, screen: PruneScreen, report: PruneReport, after: SystemDf
    ) -> None:
        fresh = after if after.entries else None
        if fresh is not None:
            self._store_df(fresh)
        logger.info(
            "Prune: %d removed, reclaimed %s bytes (estimated %s)",
            report.removed,
            report.reclaimed_bytes,
            report.estimated_bytes,
        )
        if screen in self.screen_stack:
            screen.show_result(report, fresh)
        else:
            self.notify(f"Pruned {report.removed} item(s)")
        self.start_refresh()

    def _prune_help(self) -> None:
        """`?` on the Prune screen: the sheet with the prune keys first."""
        rows = [*self._help_rows(), *PRUNE_ROWS]
        self.push_screen(HelpScreen(rows, self._view.palette, None, first=S_PRUNE))

    # --- Inspect ---

    def _inspect_candidate(self, c: Candidate) -> None:
        kind = _INSPECT_KIND.get(c.target)
        if kind is None:
            self.notify("Nothing to inspect for the build cache", severity="warning")
            return
        ref = c.item.id if kind in ("container", "image") else c.name
        self._execute_inspect(kind, ref, c.name)
